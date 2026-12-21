"""The research search tool: DuckDuckGo parsing and provider selection."""

from __future__ import annotations

import time
import urllib.request
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.tools import academic, research
from khoailanggraph.tools.sources import AcademicSources, ApiSource, sources_of
from support.settings import make_settings

if TYPE_CHECKING:
    import pytest

    from khoailanggraph.settings import Settings

_DDGL_PAGE = """
<div class="result results_links results_links_deep web-result ">
  <h2 class="result__heading">
    <a rel="nofollow" class="result__a"
       href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.edu%2Fsurvey&amp;rut=abc">
       Student survey &amp; findings</a>
  </h2>
  <a class="result__snippet"
     href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.edu%2Fsurvey&amp;rut=abc">
    61% said they would <b>stop using</b> a tool that needs more taps.</a>
</div>
<div class="result result--ad ad-wrapper">
  <a rel="nofollow" class="result__a" href="//duckduckgo.com/y.js?ad_domain=spam">
     Buy mentoring now</a>
</div>
<div class="result results_links web-result">
  <a rel="nofollow" class="result__a" href="https://duckduckgo.com/internal">Internal page</a>
</div>
"""


def _search_of(settings: Settings) -> research.ResearchSearch:
    """The search a run of these settings uses."""
    return research.make_research_search(settings.research, settings.runs.tool_timeout)


def test_parse_duckduckgo_html_keeps_real_rows_only() -> None:
    rows = research.parse_duckduckgo_html(_DDGL_PAGE)

    assert len(rows) == 1
    title, url, snippet = rows[0]
    assert title == "Student survey & findings"
    assert url == "https://example.edu/survey"
    assert snippet == "61% said they would stop using a tool that needs more taps."


def test_research_queries_follow_the_plan() -> None:
    queries = research.research_queries(
        ["Mentor profiles, vetting, and verification expectations."],
        ["University students seeking mentorship, spanning levels."],
    )

    assert queries == [
        "University students seeking mentorship needs",
        "Mentor profiles vetting verification",
    ]


def test_live_mode_prefers_tavily_then_the_keyless_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    web_calls: list[str] = []

    def fake_tavily(
        queries: list[str], *, api_key: str, source: ApiSource, options: object = None
    ) -> list[dict[str, str]]:
        web_calls.append(api_key)
        return []

    monkeypatch.setattr(research, "search_tavily", fake_tavily)
    monkeypatch.setattr(research, "search_keyless", lambda queries, **_: [])
    monkeypatch.setattr(research, "search_academic", lambda queries, **_: [])

    _search_of(make_settings(app_env="test", tavily_api_key="test-key"))(["q"])
    assert web_calls == ["test-key"]

    web_only = make_settings(app_env="test", tavily_api_key=None, academic_search_enabled=False)
    assert _search_of(web_only)(["q"]) == []


def test_academic_hits_join_the_web_hits_without_duplicate_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_keys: list[str | None] = []
    web = {
        "title": "Web",
        "url": "https://a.test/x",
        "publisher": "a.test",
        "year": "",
        "text": "w",
    }
    paper = {
        "title": "Paper",
        "url": "https://doi.org/1",
        "publisher": "J",
        "year": "2020",
        "text": "p",
    }
    monkeypatch.setattr(research, "search_keyless", lambda queries, **_: [dict(web)])

    def fake_academic(
        queries: list[str],
        *,
        sources: AcademicSources,
        openalex_api_key: str | None = None,
        deadline: float | None = None,
    ) -> list[dict[str, str]]:
        seen_keys.append(openalex_api_key)
        return [dict(web), dict(paper)]

    monkeypatch.setattr(research, "search_academic", fake_academic)

    settings = make_settings(app_env="test", tavily_api_key=None, openalex_api_key="oa-key")
    hits = _search_of(settings)(["q"])

    assert [hit["url"] for hit in hits] == ["https://a.test/x", "https://doi.org/1"]
    assert seen_keys == ["oa-key"]


def test_abstract_is_rebuilt_from_the_openalex_inverted_index() -> None:
    inverted = {"Mentors": [0], "need": [1], "clear": [2, 4], "rules": [3]}

    assert academic._abstract_of(inverted) == "Mentors need clear rules clear"  # noqa: SLF001 - older than the rule
    assert academic._abstract_of(None) == ""  # noqa: SLF001 - older than the rule


def test_parse_arxiv_atom_keeps_entries_with_an_abstract() -> None:
    feed = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>http://arxiv.org/abs/1234.5678v1</id><published>2021-03-04T00:00:00Z</published>
        <title>  Eliciting
          needs </title><summary>  Interviews with   users.  </summary></entry>
      <entry><id>http://arxiv.org/abs/0000.0000v1</id><title>No abstract</title>
        <summary> </summary></entry>
    </feed>"""

    assert academic.parse_arxiv_atom(feed) == [
        {
            "title": "Eliciting needs",
            "url": "http://arxiv.org/abs/1234.5678v1",
            "publisher": "arxiv.org",
            "year": "2021",
            "text": "Interviews with users.",
        }
    ]
    assert academic.parse_arxiv_atom("not xml") == []


def test_extract_page_text_drops_noise_and_collapses() -> None:
    page = """
    <html><head><style>.x { color: red; }</style><script>alert("x")</script></head>
    <body><nav>Menu Home About</nav>
      <main><p>Commuters report circling lots for 10 to 15 minutes.</p>
      <p>   Second   paragraph.  </p></main>
      <footer>Copyright junk</footer></body></html>
    """
    text = research.extract_page_text(page)

    assert "alert" not in text
    assert "color: red" not in text
    assert "circling lots for 10 to 15 minutes" in text
    assert "Second paragraph." in text


def test_academic_sources_start_no_request_after_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a request started after the deadline")  # noqa: EM101, TRY003 - older than the rule

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    past = time.monotonic() - 1.0

    reader = HttpReader(
        timeout=timedelta(seconds=1.0),
        max_attempts=2,
        retry_delay=timedelta(seconds=0.5),
        max_retry_delay=timedelta(seconds=4.0),
        max_retry_after=timedelta(seconds=30.0),
        min_timeout=timedelta(milliseconds=100),
    )
    source = ApiSource(reader=reader, results_per_query=3)
    sources = AcademicSources(openalex=source, arxiv=source)
    assert academic.search_academic(["q", "r"], sources=sources, deadline=past) == []


def test_the_domain_options_of_a_search_keep_or_drop_pages() -> None:
    hits = [
        {"title": "A", "url": "https://www.reddit.com/r/x/1"},
        {"title": "B", "url": "https://old.reddit.com/r/x/2"},
        {"title": "C", "url": "https://library.example.edu/rules"},
    ]

    only = research.filter_by_domain(hits, allowed=["reddit.com"])
    without = research.filter_by_domain(hits, blocked=["example.edu"])

    assert [hit["title"] for hit in only] == ["A", "B"]
    assert [hit["title"] for hit in without] == ["A", "B"]
    assert research.filter_by_domain(hits) == hits


def test_tavily_takes_the_domains_the_news_flag_and_the_count_of_a_search() -> None:
    plain = research._tavily_body("k", "q", {}, 8)  # noqa: SLF001 - older than the rule
    aimed = research._tavily_body(  # noqa: SLF001 - older than the rule
        "k",
        "q",
        {
            "allowed_domains": ["reddit.com"],
            "blocked_domains": ["a.test"],
            "news": True,
            "max_results": 3,
        },
        8,
    )

    assert "include_domains" not in plain
    assert "topic" not in plain
    assert aimed["include_domains"] == ["reddit.com"]
    assert aimed["exclude_domains"] == ["a.test"]
    assert aimed["topic"] == "news"
    assert aimed["max_results"] == 3


def test_duckduckgo_reads_the_page_of_a_short_snippet_only_and_pauses_between_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [("Short", "https://a.test", "x"), ("Long", "https://b.test", "y" * 10)]
    monkeypatch.setattr(research, "parse_duckduckgo_html", lambda _page: rows)
    monkeypatch.setattr(HttpReader, "read", lambda *_args, **_kwargs: b"the whole page")
    pauses: list[float] = []
    monkeypatch.setattr(time, "sleep", pauses.append)
    settings = make_settings(
        duckduckgo_query_delay="20ms", duckduckgo_max_pages=2, duckduckgo_min_snippet_chars=5
    )
    source = sources_of(settings.research).keyless.duckduckgo

    hits = research.search_duckduckgo(["q", "r"], source=source)

    assert [hit["text"] for hit in hits] == ["the whole page", "y" * 10]
    assert pauses == [0.02]
