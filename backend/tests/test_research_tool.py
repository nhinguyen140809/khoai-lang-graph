"""The research search tool: DuckDuckGo parsing and provider selection."""

from __future__ import annotations

import time
import urllib.request
from typing import TYPE_CHECKING

from khoailanggraph.settings import Settings
from khoailanggraph.tools import research

if TYPE_CHECKING:
    import pytest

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
        queries: list[str], *, api_key: str, options: object = None
    ) -> list[dict[str, str]]:
        web_calls.append(api_key)
        return []

    monkeypatch.setattr(research, "tavily_research_search", fake_tavily)
    monkeypatch.setattr(research, "live_research_search", lambda queries: [])
    monkeypatch.setattr(research, "academic_research_search", lambda queries, **_: [])

    research.make_research_search(Settings(app_env="test", tavily_api_key="test-key"))(["q"])
    assert web_calls == ["test-key"]

    web_only = Settings(app_env="test", tavily_api_key=None, research_academic=False)
    assert research.make_research_search(web_only)(["q"]) == []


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
    monkeypatch.setattr(research, "live_research_search", lambda queries: [dict(web)])

    def fake_academic(
        queries: list[str], *, openalex_api_key: str | None = None, deadline: float | None = None
    ) -> list[dict[str, str]]:
        seen_keys.append(openalex_api_key)
        return [dict(web), dict(paper)]

    monkeypatch.setattr(research, "academic_research_search", fake_academic)

    settings = Settings(app_env="test", tavily_api_key=None, openalex_api_key="oa-key")
    hits = research.make_research_search(settings)(["q"])

    assert [hit["url"] for hit in hits] == ["https://a.test/x", "https://doi.org/1"]
    assert seen_keys == ["oa-key"]


def test_abstract_is_rebuilt_from_the_openalex_inverted_index() -> None:
    inverted = {"Mentors": [0], "need": [1], "clear": [2, 4], "rules": [3]}

    assert research._abstract_of(inverted) == "Mentors need clear rules clear"
    assert research._abstract_of(None) == ""


def test_parse_arxiv_atom_keeps_entries_with_an_abstract() -> None:
    feed = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>http://arxiv.org/abs/1234.5678v1</id><published>2021-03-04T00:00:00Z</published>
        <title>  Eliciting
          needs </title><summary>  Interviews with   users.  </summary></entry>
      <entry><id>http://arxiv.org/abs/0000.0000v1</id><title>No abstract</title>
        <summary> </summary></entry>
    </feed>"""

    assert research.parse_arxiv_atom(feed) == [
        {
            "title": "Eliciting needs",
            "url": "http://arxiv.org/abs/1234.5678v1",
            "publisher": "arxiv.org",
            "year": "2021",
            "text": "Interviews with users.",
        }
    ]
    assert research.parse_arxiv_atom("not xml") == []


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
        raise AssertionError("a request started after the deadline")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    past = time.monotonic() - 1.0

    assert research.academic_research_search(["q", "r"], deadline=past) == []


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
    plain = research._tavily_body("k", "q", {})
    aimed = research._tavily_body(
        "k",
        "q",
        {
            "allowed_domains": ["reddit.com"],
            "blocked_domains": ["a.test"],
            "news": True,
            "max_results": 3,
        },
    )

    assert "include_domains" not in plain
    assert "topic" not in plain
    assert aimed["include_domains"] == ["reddit.com"]
    assert aimed["exclude_domains"] == ["a.test"]
    assert aimed["topic"] == "news"
    assert aimed["max_results"] == 3


def test_tavily_asks_for_the_page_text_and_a_hit_carries_it() -> None:
    assert research._tavily_body("k", "q", {})["include_raw_content"] == "text"
    page = "Commuters say they circle the lots.\n\n  " + "They give up and park off campus. " * 40
    hit = research.tavily_hit(
        {"title": "T", "url": "https://a.test/x", "content": "Commuters say", "raw_content": page}
    )
    assert hit["text"].startswith("Commuters say they circle the lots. They give up")
    assert len(hit["text"]) > len("Commuters say")
    bare = research.tavily_hit({"title": "T", "url": "https://a.test/y", "content": "snippet"})
    assert bare["text"] == "snippet", "without the page text the snippet stays"


def test_a_thin_hit_is_read_from_its_page_and_a_refusing_site_keeps_its_snippet() -> None:
    hits = [
        {"url": "https://a.test/thin", "text": "one sentence"},
        {"url": "https://b.test/refuses", "text": "another sentence"},
        {"url": "https://c.test/full", "text": "x" * 500},
    ]
    pages = {"https://a.test/thin": "The whole page. " * 40, "https://b.test/refuses": ""}
    read: list[str] = []

    def fetch(url: str) -> str:
        read.append(url)
        return pages[url]

    out = research.read_thin_pages(hits, fetch)

    assert out[0]["text"].startswith("The whole page.")
    assert out[1]["text"] == "another sentence"
    assert sorted(read) == ["https://a.test/thin", "https://b.test/refuses"], "full hits not read"


def test_research_without_the_search_key_says_so_in_the_log() -> None:
    """D6.3: a configured search that cannot run as configured is loud, not a quietly thinner
    corpus."""
    from structlog.testing import capture_logs  # noqa: PLC0415

    from khoailanggraph.settings import Settings  # noqa: PLC0415
    from khoailanggraph.tools.research import make_research_search  # noqa: PLC0415

    with capture_logs() as logs:
        make_research_search(Settings(app_env="test", tavily_api_key=None))
    assert any("TAVILY_API_KEY" in entry["event"] for entry in logs)
