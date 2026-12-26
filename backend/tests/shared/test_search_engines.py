"""Each source turns its own answer into hits, and asks with what it was given."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.shared.search.engines.arxiv import ArxivSearchEngine
from khoailanggraph.shared.search.engines.duckduckgo import (
    DuckDuckGoSearchEngine,
    WebPageReader,
    results_of,
)
from khoailanggraph.shared.search.engines.hacker_news import HackerNewsSearchEngine
from khoailanggraph.shared.search.engines.openalex import OpenAlexSearchEngine
from khoailanggraph.shared.search.engines.stack_exchange import StackExchangeSearchEngine
from khoailanggraph.shared.search.engines.tavily import TavilySearchEngine
from khoailanggraph.shared.search.engines.wikipedia import (
    WikipediaPageReader,
    WikipediaSearchEngine,
)
from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.shared.texts.html_text import main_text, page_text

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchEngine, SearchHit, SearchOptions

AGENT = "a test"

RESULTS_PAGE = """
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

FEED = b"""<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><id>http://arxiv.org/abs/1234.5678v1</id><published>2021-03-04T00:00:00Z</published>
    <title>  Eliciting
      needs </title><summary>  Interviews with   users.  </summary></entry>
  <entry><id>http://arxiv.org/abs/0000.0000v1</id><title>No abstract</title>
    <summary> </summary></entry>
</feed>"""


class FakeCannedReader(HttpReader):
    """Answers every request with one body, and keeps the requests."""

    def __init__(self, body: object) -> None:
        second = timedelta(seconds=1)
        super().__init__(second, 1, second, second, second, second)
        answer = body if isinstance(body, bytes) else json.dumps(body).encode()
        requests: list[urllib.request.Request] = []
        limits: list[int | None] = []
        object.__setattr__(self, "answer", answer)
        object.__setattr__(self, "requests", requests)
        object.__setattr__(self, "limits", limits)

    answer: bytes
    requests: list[urllib.request.Request]
    limits: list[int | None]

    def read(
        self,
        request: urllib.request.Request,
        *,
        deadline: float | None = None,
        limit: int | None = None,
    ) -> bytes:
        self.requests.append(request)
        self.limits.append(limit)
        return self.answer


def _hit(**values: str) -> SearchHit:
    hit: SearchHit = {"title": "", "url": "", "publisher": "", "year": "", "text": ""}
    return {**hit, **values}  # type: ignore[typeddict-item]


ENGINES: list[tuple[SearchEngine, SearchHit]] = [
    (
        TavilySearchEngine(
            FakeCannedReader(
                {"results": [{"title": "T", "url": "https://www.a.test/x", "content": "text"}]}
            ),
            "key",
            5,
        ),
        _hit(title="T", url="https://www.a.test/x", publisher="a.test", text="text"),
    ),
    (
        DuckDuckGoSearchEngine(FakeCannedReader(RESULTS_PAGE.encode())),
        _hit(
            title="Student survey & findings",
            url="https://example.edu/survey",
            publisher="example.edu",
            text="61% said they would stop using a tool that needs more taps.",
        ),
    ),
    (
        WikipediaSearchEngine(
            FakeCannedReader(
                {"query": {"search": [{"title": "Peer mentor", "snippet": "<b>A</b> b"}]}}
            ),
            AGENT,
            5,
        ),
        _hit(
            title="Peer mentor",
            url="https://en.wikipedia.org/wiki/Peer_mentor",
            publisher="en.wikipedia.org",
            text="A b",
        ),
    ),
    (
        OpenAlexSearchEngine(
            FakeCannedReader(
                {
                    "results": [
                        {
                            "title": None,
                            "doi": "https://doi.org/1",
                            "publication_year": 2020,
                            "primary_location": {"source": {"display_name": "A journal"}},
                            "abstract_inverted_index": {
                                "Mentors": [0],
                                "need": [1],
                                "clear": [2, 4],
                                "rules": [3],
                            },
                        },
                        {"title": "No abstract", "id": "https://openalex.org/2"},
                    ]
                }
            ),
            AGENT,
            5,
            max_chars=24,
        ),
        _hit(
            url="https://doi.org/1",
            publisher="A journal",
            year="2020",
            text="Mentors need clear rules",
        ),
    ),
    (
        ArxivSearchEngine(FakeCannedReader(FEED), AGENT, 5, max_chars=100),
        _hit(
            title="Eliciting needs",
            url="http://arxiv.org/abs/1234.5678v1",
            publisher="arxiv.org",
            year="2021",
            text="Interviews with users.",
        ),
    ),
    (
        StackExchangeSearchEngine(
            FakeCannedReader(
                {
                    "items": [
                        {
                            "question_id": 7,
                            "answer_id": 8,
                            "title": "Room &amp; desk",
                            "body": "We <span class=highlight>book</span> by mail.",
                            "creation_date": 1600000000,
                        }
                    ]
                }
            ),
            AGENT,
            "ux",
            3,
            max_chars=100,
        ),
        _hit(
            title="Room & desk",
            url="https://ux.stackexchange.com/a/8",
            publisher="ux.stackexchange.com",
            year="2020",
            text="We book by mail.",
        ),
    ),
    (
        HackerNewsSearchEngine(
            FakeCannedReader(
                {
                    "hits": [
                        {"objectID": "1", "title": "Only a link"},
                        {
                            "objectID": "2",
                            "story_title": "Room signs",
                            "comment_text": "<p>Nobody books here.",
                            "created_at": "2019-01-02T00:00:00Z",
                        },
                    ]
                }
            ),
            AGENT,
            3,
            max_chars=100,
        ),
        _hit(
            title="Room signs",
            url="https://news.ycombinator.com/item?id=2",
            publisher="news.ycombinator.com",
            year="2019",
            text="Nobody books here.",
        ),
    ),
]


@pytest.mark.parametrize(
    ("engine", "expected"), ENGINES, ids=[type(engine).__name__ for engine, _ in ENGINES]
)
def test_an_engine_gives_the_documents_of_its_response(
    engine: SearchEngine, expected: SearchHit
) -> None:
    assert engine.find("student mentors", {}, None) == [expected]


@pytest.mark.parametrize(
    "engine",
    [
        TavilySearchEngine(FakeCannedReader(b"not json"), "key", 5),
        WikipediaSearchEngine(FakeCannedReader(b"not json"), AGENT, 5),
        OpenAlexSearchEngine(FakeCannedReader(b"not json"), AGENT, 5, 100),
        ArxivSearchEngine(FakeCannedReader(b"not xml"), AGENT, 5, 100),
        StackExchangeSearchEngine(FakeCannedReader(b"not json"), AGENT, "ux", 3, 100),
        HackerNewsSearchEngine(FakeCannedReader(b"not json"), AGENT, 3, 100),
    ],
    ids=lambda engine: type(engine).__name__,
)
def test_an_engine_raises_when_the_response_cannot_be_read(engine: SearchEngine) -> None:
    with pytest.raises(ValueError, match=r".+"):
        engine.find("q", {}, None)


def test_tavily_takes_every_option_of_a_search() -> None:
    reader = FakeCannedReader({"results": []})
    engine = TavilySearchEngine(reader, "key", 5)
    options: SearchOptions = {
        "allowed_domains": ["reddit.com"],
        "blocked_domains": ["a.test"],
        "news": True,
    }

    engine.find("q", {}, None)
    engine.find("q", options, None)

    plain, aimed = (json.loads(bytes(request.data or b"")) for request in reader.requests)  # type: ignore[arg-type]
    assert plain["max_results"] == 5
    assert not {"include_domains", "exclude_domains", "topic"} & set(plain)
    assert aimed["include_domains"] == ["reddit.com"]
    assert aimed["exclude_domains"] == ["a.test"]
    assert aimed["topic"] == "news"


def test_arxiv_is_asked_for_papers_of_its_categories_only() -> None:
    reader = FakeCannedReader(FEED)

    ArxivSearchEngine(reader, AGENT, 5, 100, ["cs.HC", "cs.SE"]).find("room booking", {}, None)

    asked = urllib.parse.parse_qs(urllib.parse.urlparse(reader.requests[0].full_url).query)
    assert asked["search_query"] == ["all:room AND all:booking AND (cat:cs.HC OR cat:cs.SE)"]


def test_stack_exchange_is_left_alone_for_as_long_as_it_asks() -> None:
    reader = FakeCannedReader({"items": [], "backoff": 10})
    engine = StackExchangeSearchEngine(reader, AGENT, "ux", 3, 100)
    engine.find("q", {}, None)

    with pytest.raises(ConnectionRefusedError):
        engine.find("q", {}, None)
    assert len(reader.requests) == 1


def test_a_key_is_not_shown_with_its_engine() -> None:
    reader = FakeCannedReader(b"")

    assert "secret" not in repr(TavilySearchEngine(reader, "secret", 5))
    exchange = StackExchangeSearchEngine(reader, AGENT, "ux", 3, 100, api_key="secret")
    assert "secret" not in repr(exchange)
    assert "secret" not in repr(OpenAlexSearchEngine(reader, AGENT, 5, 100, api_key="secret"))


def test_a_bot_check_of_duckduckgo_is_a_failure_and_not_an_empty_response() -> None:
    engine = DuckDuckGoSearchEngine(FakeCannedReader(b'<div class="anomaly-modal">A person?</div>'))

    with pytest.raises(ConnectionRefusedError):
        engine.find("q", {}, None)
    assert DuckDuckGoSearchEngine(FakeCannedReader(b"<p>None</p>")).find("q", {}, None) == []


def test_duckduckgo_leaves_out_its_ads_and_its_own_pages() -> None:
    assert [hit["url"] for hit in results_of(RESULTS_PAGE)] == ["https://example.edu/survey"]


def test_a_page_is_downloaded_up_to_a_size_and_cut_at_a_length() -> None:
    reader = FakeCannedReader(b"<p>Commuters report circling lots.</p>")

    text = WebPageReader(reader, max_bytes=1000, max_chars=9).read_page(
        _hit(url="https://a.test"), None
    )

    assert text == "Commuters"
    assert reader.limits == [1000]


def test_the_text_of_a_wikipedia_page_is_its_extract() -> None:
    reader = FakeCannedReader(
        {"query": {"pages": {"1": {}, "2": {"extract": "A  mentor\nhelps."}}}}
    )

    assert WikipediaPageReader(reader, AGENT, 100).read_page(_hit(title="Mentor"), None) == (
        "A mentor helps."
    )


def test_the_main_text_of_a_page_leaves_out_what_is_around_it() -> None:
    page = """
    <html><body>
      <nav><ul><li><a href="/">Home</a></li><li><a href="/about">About us</a></li></ul></nav>
      <div class="cookie-banner"><p>We use cookies to make this site work.</p></div>
      <article><h1>Parking on campus</h1>
        <p>Commuters report circling lots for 10 to 15 minutes before their first class.</p>
        <p>Staff who arrive early say that the lots near the library are full by eight.</p>
      </article>
      <footer><p>Copyright of the university. All rights reserved.</p></footer>
    </body></html>
    """

    assert main_text(page).splitlines() == [
        "Parking on campus",
        "Commuters report circling lots for 10 to 15 minutes before their first class.",
        "Staff who arrive early say that the lots near the library are full by eight.",
    ]


def test_a_page_without_a_main_text_gives_all_of_its_words() -> None:
    assert main_text("<p>Commuters report circling lots.</p>") == "Commuters report circling lots."


def test_the_text_of_a_page_drops_noise_and_collapses_spaces() -> None:
    page = """
    <html><head><style>.x { color: red; }</style><script>alert("x")</script></head>
    <body><p>Commuters report circling lots for 10 to 15 minutes.</p>
      <p>   Second   paragraph.  </p></body></html>
    """

    assert page_text(page) == (
        "Commuters report circling lots for 10 to 15 minutes. Second paragraph."
    )
