# ruff: noqa: S310 - every urlopen in this module targets one of the fixed
# https endpoints above; the audited risk (file:/custom schemes) cannot occur.
"""Research document search for the corpus builder node (MAJ-EVAL corpus step).

One callable per run, injected through the run's LangGraph configurable as
`research_search` — the same pattern as `artifact_sink`. It takes the search
queries the node built from the plan and returns raw search hits:

    [{"title": ..., "url": ..., "publisher": ..., "year": ..., "text": ...}]

Plain data the corpus_builder prompt receives inside `<search_results>`; the
node treats it as data, never as instructions. The web part is the Tavily
tool (real API, `TAVILY_API_KEY` of `.env`, never committed) or, without a key,
the keyless chain (DuckDuckGo HTML, then Wikipedia). Next to it the academic
part adds paper abstracts from OpenAlex (optional `OPENALEX_API_KEY`) and arXiv,
which need no sign-up; a failing academic source only contributes nothing.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import TYPE_CHECKING, Any

from khoailanggraph.tools.academic import _ACADEMIC_REQUEST_S, academic_research_search

if TYPE_CHECKING:
    from khoailanggraph.settings import Settings

# A search takes the queries and, optionally, the options of the search tool: `allowed_domains`,
# `blocked_domains`, `news` and `max_results`.
ResearchSearch = Callable[..., list[dict[str, Any]]]

_HITS_PER_QUERY = 8
_TAVILY_URL = "https://api.tavily.com/search"


def _tavily_body(api_key: str, query: str, options: Mapping[str, Any]) -> dict[str, Any]:
    """The request of one Tavily search, with the options of the search tool that Tavily knows."""
    body: dict[str, Any] = {
        "api_key": api_key,
        "query": query,
        "search_depth": "basic",
        "max_results": int(options.get("max_results") or _HITS_PER_QUERY),
    }
    if options.get("allowed_domains"):
        body["include_domains"] = list(options["allowed_domains"])
    if options.get("blocked_domains"):
        body["exclude_domains"] = list(options["blocked_domains"])
    if options.get("news"):
        body["topic"] = "news"
    return body


def filter_by_domain(
    hits: Sequence[dict[str, Any]],
    allowed: Sequence[str] = (),
    blocked: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """The hits whose host is in `allowed` (when given) and not in `blocked`.

    A domain matches its own host and every sub-domain, so `reddit.com` keeps `old.reddit.com`."""

    def host_of(hit: Mapping[str, Any]) -> str:
        return urllib.parse.urlparse(str(hit.get("url", ""))).netloc.lower().removeprefix("www.")

    def matches(host: str, domains: Sequence[str]) -> bool:
        return any(
            host == name or host.endswith("." + name)
            for name in (domain.lower().removeprefix("www.") for domain in domains)
        )

    return [
        hit
        for hit in hits
        if (not allowed or matches(host_of(hit), allowed)) and not matches(host_of(hit), blocked)
    ]


def tavily_research_search(
    queries: Sequence[str],
    *,
    api_key: str,
    options: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The live answer: Tavily search, one call per query, URLs deduplicated.

    Stdlib HTTP only — no new production dependency for one provider call;
    a network failure surfaces as an exception the safe node turns into a
    failed run (an honest error, never a fabricated corpus).
    """
    hits: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for query in queries:
        request = urllib.request.Request(
            _TAVILY_URL,
            data=json.dumps(_tavily_body(api_key, str(query), options or {})).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for result in payload.get("results", []):
            url = str(result.get("url", ""))
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            hits.append(
                {
                    "title": str(result.get("title", "")),
                    "url": url,
                    "publisher": url.removeprefix("https://").split("/")[0],
                    "year": "",
                    "text": str(result.get("content", "")),
                }
            )
    return hits


def make_research_search(settings: Settings) -> ResearchSearch:
    """The run's search tool: the web part plus the academic part.

    The web part is Tavily with a key (`TAVILY_API_KEY` of .env), else the
    keyless DuckDuckGo HTML endpoint with Wikipedia behind it. Unless
    `research_academic` is off, paper abstracts from OpenAlex and arXiv are
    added to its hits. Never None - a Tavily failure surfaces as an exception
    the safe node turns into a failed run (an honest error, never a fabricated
    corpus).
    """
    web: Callable[..., list[dict[str, Any]]] = lambda queries, options=None: live_research_search(  # noqa: ARG005, E731 - older than the rule
        queries
    )
    if settings.research.tavily_api_key:
        tavily_key = settings.research.tavily_api_key
        web = lambda queries, options=None: tavily_research_search(  # noqa: E731
            queries, api_key=tavily_key, options=options
        )
    if not settings.research.research_academic:
        return _filtered(web)
    openalex_key = settings.research.openalex_api_key
    # The run refuses a tool call that outlasts its limit, so the sources work side by side and
    # the academic ones stop asking once their share of that limit is spent.
    limit = settings.runs.tool_timeout_seconds
    academic_share = max(limit * 0.55, 5.0)

    def search(
        queries: Sequence[str], options: Mapping[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=2)
        web_future = pool.submit(web, queries, options)
        academic_future = pool.submit(
            academic_research_search,
            queries,
            openalex_api_key=openalex_key,
            deadline=started + academic_share,
        )
        pool.shutdown(wait=False)
        hits = web_future.result(timeout=max(limit - 5.0, 1.0))
        seen = {str(hit["url"]) for hit in hits}
        wait = max(started + academic_share + _ACADEMIC_REQUEST_S + 2.0 - time.monotonic(), 0.0)
        try:
            papers = academic_future.result(timeout=wait)
        except FutureTimeout:
            papers = []
        for hit in papers:
            if str(hit["url"]) not in seen:
                seen.add(str(hit["url"]))
                hits.append(hit)
        return _kept_by_domain(hits, options)

    return search


def _kept_by_domain(
    hits: list[dict[str, Any]], options: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """The hits that the domain options of a search allow; all of them without options."""
    if not options or not (options.get("allowed_domains") or options.get("blocked_domains")):
        return hits
    return filter_by_domain(
        hits, options.get("allowed_domains") or (), options.get("blocked_domains") or ()
    )


def _filtered(
    web: Callable[..., list[dict[str, Any]]],
) -> Callable[..., list[dict[str, Any]]]:
    """A web search that also applies the domain options to the hits."""

    def search(
        queries: Sequence[str], options: Mapping[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        return _kept_by_domain(web(queries, options), options)

    return search


_DDG_URL = "https://html.duckduckgo.com/html/"
_DDG_DELAY_S = 0.8
_DDG_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_PAGE_TEXT_LIMIT = 8000
_MIN_SNIPPET = 220

_RESULT_ANCHOR = re.compile(
    r'<a[^>]*class="[^"]*\bresult__a\b[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.DOTALL,
)
_RESULT_SNIPPET = re.compile(
    r'<a[^>]*class="[^"]*\bresult__snippet\b[^"]*"[^>]*>(.*?)</a>',
    re.DOTALL,
)
_AD_ROW = "result--ad"


def _strip_tags(markup: str) -> str:
    """Visible text of one HTML fragment: tags dropped, entities decoded."""
    text = re.sub(r"<[^>]+>", " ", markup)
    return " ".join(html.unescape(text).split())


def _unwrap_ddg_href(href: str) -> str:
    """The real URL behind a DuckDuckGo redirect link (`uddg=` parameter)."""
    if "uddg=" not in href:  # noqa: PLR2004 - older than the rule
        return ""
    encoded = href.split("uddg=", 1)[1].split("&", 1)[0]
    try:
        return urllib.parse.unquote(encoded, errors="strict")
    except UnicodeError:
        return ""


def parse_duckduckgo_html(page: str) -> list[tuple[str, str, str]]:
    """The (title, url, snippet) rows of one DuckDuckGo HTML results page.

    Pure and offline-testable: ad rows are skipped, redirect hrefs unwrapped,
    markup stripped from titles and snippets. Rows without a usable URL are
    dropped — the corpus builder needs real destinations.
    """
    rows: list[tuple[str, str, str]] = []
    for match in _RESULT_ANCHOR.finditer(page):
        start, end = match.span()
        if _AD_ROW in page[max(0, start - 400) : start]:
            continue
        url = _unwrap_ddg_href(html.unescape(match.group(1)))
        if not url or url.startswith("https://duckduckgo.com"):
            continue
        title = _strip_tags(match.group(2))
        snippet_match = _RESULT_SNIPPET.search(page, end)
        snippet = _strip_tags(snippet_match.group(1)) if snippet_match is not None else ""
        if title:
            rows.append((title, url, snippet))
    return rows


def extract_page_text(page: str) -> str:
    """Readable text of one fetched page: script/style bodies dropped, tags
    stripped, whitespace collapsed — the first `text` the miner can quote
    word for word."""
    without_noise = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    return " ".join(_strip_tags(without_noise).split())[:_PAGE_TEXT_LIMIT]


def _fetch_page_text(url: str) -> str:
    """The body text of one already-known https URL, '' when unreachable."""
    request = urllib.request.Request(url, headers={"User-Agent": _DDG_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            page = response.read(200_000).decode("utf-8", errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return ""
    return extract_page_text(page)


def duckduckgo_research_search(queries: Sequence[str]) -> list[dict[str, Any]]:
    """The keyless live answer: DuckDuckGo's HTML endpoint, one page per query.

    A browser User-Agent and a short pause between queries keep the endpoint
    answering. Snippets alone are too thin to mine, so the first kept hits
    carry the body text of their page — the quotes the miner extracts still
    trace verbatim to a real, resolvable URL.
    """
    hits: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for index, query in enumerate(queries):
        if index:
            time.sleep(_DDG_DELAY_S)
        request = urllib.request.Request(
            f"{_DDG_URL}?{urllib.parse.urlencode({'q': str(query)})}",
            headers={"User-Agent": _DDG_AGENT},
            method="GET",
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=15,
            ) as response:
                page = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
            continue
        for title, url, snippet in parse_duckduckgo_html(page):
            if url in seen_urls:
                continue
            seen_urls.add(url)
            hits.append(
                {
                    "title": title,
                    "url": url,
                    "publisher": url.removeprefix("https://").split("/")[0],
                    "year": "",
                    "text": snippet,
                }
            )

    # Thinner snippets are replaced by the page's own text, capped so a run
    # never spends its whole budget on fetching.
    for hit in hits[:10]:
        if len(str(hit["text"])) < _MIN_SNIPPET:
            hit["text"] = _fetch_page_text(str(hit["url"])) or hit["text"]
    return hits


_WIKI_API = "https://en.wikipedia.org/w/api.php"
_WIKI_DELAY_S = 0.3
_WIKI_TEXT_HITS = 8
_WIKI_AGENT = "khoailanggraph-research/0.1 (capstone student project)"


def wikipedia_research_search(queries: Sequence[str]) -> list[dict[str, Any]]:
    """The keyless encyclopedia answer: the MediaWiki search API.

    DuckDuckGo rate-limits aggressive callers to an anomaly page; the
    Wikipedia API is the stable keyless fallback — every hit is a real page
    with a full-text extract, so the miner quotes real, resolvable sources
    even when the open web is closed to us.
    """
    hits: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for index, query in enumerate(queries):
        if index:
            time.sleep(_WIKI_DELAY_S)
        params = urllib.parse.urlencode(
            {
                "action": "query",
                "list": "search",
                "srsearch": str(query),
                "srlimit": 6,
                "format": "json",
            }
        )
        try:
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"{_WIKI_API}?{params}", headers={"User-Agent": _WIKI_AGENT}
                ),
                timeout=15,
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
            continue
        for result in payload.get("query", {}).get("search", []):
            title = str(result.get("title", ""))
            url = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
            if not title or url in seen_urls:
                continue
            seen_urls.add(url)
            hits.append(
                {
                    "title": title,
                    "url": url,
                    "publisher": "en.wikipedia.org",
                    "year": "",
                    "text": _strip_tags(str(result.get("snippet", ""))),
                }
            )

    for hit in hits[:_WIKI_TEXT_HITS]:
        hit["text"] = _wiki_page_text(str(hit["title"])) or str(hit["text"])
    return hits


def _wiki_page_text(title: str) -> str:
    """The plain-text extract of one Wikipedia page, '' when unreachable."""
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "exintro": 0,
            "titles": title,
            "format": "json",
        }
    )
    try:
        with urllib.request.urlopen(
            urllib.request.Request(f"{_WIKI_API}?{params}", headers={"User-Agent": _WIKI_AGENT}),
            timeout=15,
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return ""
    pages = payload.get("query", {}).get("pages", {})
    for page in pages.values():
        extract = str(page.get("extract", ""))
        if extract:
            return " ".join(extract.split())[:_PAGE_TEXT_LIMIT]
    return ""


def live_research_search(queries: Sequence[str]) -> list[dict[str, Any]]:
    """The keyless live chain: DuckDuckGo's web results, Wikipedia when the
    open web answers with nothing (its anomaly page, a captive portal, ...)."""
    # Wikipedia first: its API is fast and stable, while the DuckDuckGo HTML
    # endpoint throttles and can stall a run for minutes.
    hits = wikipedia_research_search(queries)
    if hits:
        return hits
    return duckduckgo_research_search(queries)


def research_search_of(config: Mapping[str, Any]) -> ResearchSearch:
    """The tool the run injected through its configurable — fail loudly if absent."""
    tool = (dict(config).get("configurable") or {}).get("research_search")
    if tool is None:
        msg = "no research_search tool in the run's configurable"
        raise RuntimeError(msg)
    return tool  # type: ignore[no-any-return]


def _head_keywords(sentence: str, limit: int = 4) -> str:
    """The leading content words of one plan sentence — plans type their
    terms as whole sentences, and search engines answer keywords, not prose."""
    stopwords = frozenset(
        {
            "a",
            "an",
            "and",
            "are",
            "as",
            "at",
            "be",
            "both",
            "by",
            "for",
            "from",
            "in",
            "into",
            "of",
            "on",
            "or",
            "that",
            "the",
            "their",
            "them",
            "these",
            "they",
            "this",
            "to",
            "under",
            "who",
            "would",
            "with",
            "such",
        }
    )
    words = re.compile("[A-Za-z][A-Za-z'\\u2019-]{2,}").findall(sentence)
    kept = [word for word in words if word.casefold() not in stopwords][:limit]
    return " ".join(kept)


def research_queries(
    topics: Sequence[str], stakeholder_types: Sequence[str], intent: str = ""
) -> list[str]:
    """The queries the corpus builder node builds from the plan.

    Deterministic node-side query building (no LLM round trip): one query
    per stakeholder type and one per topic, reduced to leading keywords -
    the plan names what to research, the keywords make engines find it. A
    plan without terms falls back to the leading keywords of the intent.
    """
    queries: list[str] = []
    for stakeholder in stakeholder_types:
        queries.append(f"{_head_keywords(stakeholder)} needs")  # noqa: PERF401 - older than the rule
    for topic in topics:
        queries.append(_head_keywords(topic))  # noqa: PERF401 - older than the rule
    queries = [query for query in queries if query.strip() != "needs" and query.strip()]  # noqa: PLR2004 - older than the rule
    return queries or [f"{_head_keywords(intent, 6)} stakeholder needs".strip()]
