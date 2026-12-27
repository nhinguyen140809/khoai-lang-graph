"""The shared search code that every source uses: the loop over queries, the filter, the page
texts, the fallback and the searches side by side."""

from __future__ import annotations

import time
from datetime import timedelta
from email.message import Message
from typing import TYPE_CHECKING
from urllib.error import HTTPError

import pytest
from structlog.testing import capture_logs

from khoailanggraph.shared.search.combinations import (
    FallbackSearch,
    MergedSearch,
    RoutedSearch,
    TimedSearch,
)
from khoailanggraph.shared.search.contract import PageReader, SearchEngine
from khoailanggraph.shared.search.engine_decorators import (
    ShorterQueryDecorator,
    TitleMatchDecorator,
)
from khoailanggraph.shared.search.engine_search import EngineSearch
from khoailanggraph.shared.search.hits import fused
from khoailanggraph.shared.search.search_decorators import (
    DomainFilterDecorator,
    FixedOptionsDecorator,
    PageTextDecorator,
    QueryWordsDecorator,
    SitesDecorator,
)
from support.search import FakeScriptedSearch, hit, urls

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions

LONG = timedelta(seconds=5)
SHORT = timedelta(milliseconds=50)


class FakeEchoEngine(SearchEngine):
    """Finds one page named after the query, and the same page for all; fails for `bad`."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def find(self, query: str, _options: SearchOptions, _deadline: float | None) -> list[SearchHit]:
        self.asked.append(query)
        if query == "bad":
            raise ConnectionError
        if query == "spent":
            address = "https://search.test/?key=secret"
            raise HTTPError(address, 432, "quota", Message(), None)
        return [hit(f"https://{query}.test"), hit("https://same.test")]


def test_every_query_is_asked_with_a_pause_and_a_url_counts_once() -> None:
    pauses: list[float] = []
    engine = FakeEchoEngine()
    search = EngineSearch("echo", engine, pause=timedelta(milliseconds=20), sleep=pauses.append)

    result = search.search(["a", " ", "b"])

    assert urls(result.hits) == ["https://same.test", "https://a.test", "https://b.test"], (
        "the page that both queries found leads"
    )
    assert result.failed == ()
    assert engine.asked == ["a", "b"], "an empty query is not asked"
    assert pauses == [0.02]


def test_a_query_that_fails_is_skipped_and_its_source_is_named() -> None:
    result = EngineSearch("echo", FakeEchoEngine()).search(["bad", "b"])

    assert urls(result.hits) == ["https://b.test", "https://same.test"]
    assert result.failed == ("echo",)


def test_a_failed_query_is_logged_with_its_http_status_and_never_its_url() -> None:
    with capture_logs() as logs:
        EngineSearch("echo", FakeEchoEngine()).search(["spent"])

    assert [(log["error"], log["status"]) for log in logs] == [("HTTPError", 432)]
    assert "secret" not in str(logs)


def test_no_query_is_asked_after_the_deadline() -> None:
    engine = FakeEchoEngine()

    result = EngineSearch("echo", engine).search(["a"], deadline=time.monotonic() - 1)

    assert result.hits == []
    assert engine.asked == []


def test_rankings_are_joined_by_place_and_agreement() -> None:
    first = [hit("https://a.test"), hit("https://b.test"), hit("https://both.test", "first")]
    second = [hit("https://c.test"), hit("https://both.test", "second"), hit("")]

    joined = fused([first, second])

    assert urls(joined) == [
        "https://both.test",
        "https://a.test",
        "https://c.test",
        "https://b.test",
    ]
    assert joined[0]["text"] == "first"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, ["https://old.reddit.com/a", "https://example.edu/b"]),
        ({"allowed_domains": ["reddit.com"]}, ["https://old.reddit.com/a"]),
        ({"blocked_domains": ["www.reddit.com"]}, ["https://example.edu/b"]),
    ],
)
def test_a_domain_stands_for_its_sub_domains(options: SearchOptions, expected: list[str]) -> None:
    inner = FakeScriptedSearch([hit("https://old.reddit.com/a"), hit("https://example.edu/b")])

    assert urls(DomainFilterDecorator(inner).search(["q"], options).hits) == expected


class FakePages(PageReader):
    """Every page reads the same, but one cannot be read."""

    def read_page(self, found: SearchHit, _deadline: float | None) -> str:
        if "broken" in found["url"]:
            raise TimeoutError
        return "the whole page"


def test_the_first_hits_with_a_short_text_get_the_text_of_their_page() -> None:
    inner = FakeScriptedSearch(
        [
            hit("https://short.test", "x"),
            hit("https://long.test", "long enough"),
            hit("https://broken.test", "x"),
            hit("https://late.test", "x"),
        ]
    )

    search = PageTextDecorator(inner, FakePages(), max_pages=3, enough_chars=5)

    read = search.search(["q"]).hits
    late = search.search(["q"], deadline=time.monotonic() - 1).hits

    assert [found["text"] for found in read] == ["the whole page", "long enough", "x", "x"]
    assert late == inner.hits, "no page is read after the deadline"


def test_a_document_at_two_addresses_counts_once_by_its_long_title() -> None:
    title = "Is peer mentoring helpful for new students"
    copies: list[SearchHit] = [
        {**hit("https://a.test"), "title": title},
        {**hit("https://b.test"), "title": title.upper()},
    ]
    short: list[SearchHit] = [
        {**hit("https://c.test"), "title": "Home"},
        {**hit("https://d.test"), "title": "Home"},
    ]

    assert urls(fused([copies])) == ["https://a.test"]
    assert urls(fused([short])) == ["https://c.test", "https://d.test"]


@pytest.mark.parametrize(
    ("preferred", "searched"), [(["a.test"], ["a.test"]), ([], ["suggested.test"])]
)
def test_the_sites_of_the_caller_replace_the_suggested_ones(
    preferred: list[str], searched: list[str]
) -> None:
    inner = FakeScriptedSearch()

    SitesDecorator(inner, ["suggested.test"]).search(["q"], {"preferred_domains": preferred})

    assert [options for _, options in inner.asked] == [{"allowed_domains": searched}]


def test_nothing_is_asked_without_a_site() -> None:
    inner = FakeScriptedSearch([hit("https://a.test")])

    assert SitesDecorator(inner).search(["q"]).hits == []
    assert inner.asked == []


def test_a_query_gets_the_words_of_a_kind_unless_it_has_one() -> None:
    inner = FakeScriptedSearch()

    QueryWordsDecorator(inner, "survey results").search(["staff survey", "staff rooms"])

    assert inner.asked[0][0] == ["staff survey", "staff rooms survey results"]


def test_fixed_options_win_over_those_of_the_caller() -> None:
    inner = FakeScriptedSearch()

    FixedOptionsDecorator(inner, {"news": True}).search(["q"], {"news": False, "route": "news"})

    assert inner.asked[0][1] == {"news": True, "route": "news"}


class FakeStrictEngine(SearchEngine):
    """Finds a page only for a query of two words at most."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def find(self, query: str, _options: SearchOptions, _deadline: float | None) -> list[SearchHit]:
        self.asked.append(query)
        return [hit("https://a.test")] if len(query.split()) <= 2 else []


def test_a_query_is_shortened_until_it_finds_something() -> None:
    engine = FakeStrictEngine()
    pauses: list[float] = []
    search = ShorterQueryDecorator(engine, (3, 2, 1), timedelta(seconds=3), pauses.append)

    assert urls(search.find("library room booking complaints", {}, None)) == ["https://a.test"]
    assert engine.asked == [
        "library room booking complaints",
        "library room booking",
        "library room",
    ]
    assert pauses == [3.0, 3.0]


class FakeTitledEngine(SearchEngine):
    """Finds the same two titles for every query."""

    def find(
        self, _query: str, _options: SearchOptions, _deadline: float | None
    ) -> list[SearchHit]:
        titles = ("How rooms are booked in our library", "Which jogging app is best")
        return [
            {**hit(f"https://{index}.test"), "title": title} for index, title in enumerate(titles)
        ]


@pytest.mark.parametrize(
    ("query", "expected"), [("library booking complaints", ["https://0.test"]), ("pets", [])]
)
def test_a_post_about_something_else_is_left_out(query: str, expected: list[str]) -> None:
    search = TitleMatchDecorator(FakeTitledEngine(), min_words=2)

    assert urls(search.find(query, {}, None)) == expected


def test_a_query_is_not_shortened_after_the_deadline() -> None:
    engine = FakeStrictEngine()

    assert ShorterQueryDecorator(engine, (2,)).find("a b c", {}, time.monotonic() - 1) == []
    assert engine.asked == ["a b c"]


def test_a_fallback_asks_the_next_search_only_when_the_first_finds_nothing() -> None:
    first, second = (
        FakeScriptedSearch([hit("https://a.test")]),
        FakeScriptedSearch([hit("https://b.test")]),
    )

    assert urls(FallbackSearch([first, second]).search(["q"]).hits) == ["https://a.test"]
    assert second.deadlines == []

    result = FallbackSearch([FakeScriptedSearch(failed=("first",)), second]).search(["q"])
    assert urls(result.hits) == ["https://b.test"]
    assert result.failed == ("first",)


def test_a_kind_is_searched_in_its_own_sources() -> None:
    papers, anywhere = FakeScriptedSearch(), FakeScriptedSearch()
    search = RoutedSearch({"study": papers}, default=anywhere)

    search.search(["a"], {"route": "study"})
    search.search(["b"], {"route": "unknown"})
    search.search(["c"])

    assert [queries for queries, _ in papers.asked] == [["a"]]
    assert [queries for queries, _ in anywhere.asked] == [["b"], ["c"]]


def test_a_route_can_be_read_from_the_queries() -> None:
    short, long = FakeScriptedSearch(), FakeScriptedSearch()
    search = RoutedSearch(
        {"short": short}, default=long, route_of=lambda queries, _: "short" * (len(queries) == 1)
    )

    search.search(["a"])
    search.search(["a", "b"])

    assert (len(short.asked), len(long.asked)) == (1, 1)


def test_the_searches_take_turns_in_the_order_they_are_listed() -> None:
    slow = FakeScriptedSearch([hit("https://a.test"), hit("https://b.test")], takes=0.05)
    quick = FakeScriptedSearch([hit("https://c.test"), hit("https://d.test")])

    result = MergedSearch(
        [TimedSearch("slow", slow, LONG, LONG), TimedSearch("quick", quick, LONG, LONG)]
    ).search(["q"])

    assert urls(result.hits) == [
        "https://a.test",
        "https://c.test",
        "https://b.test",
        "https://d.test",
    ]


def test_a_late_part_is_left_out_and_named() -> None:
    late = FakeScriptedSearch([hit("https://late.test")], takes=0.3)
    quick = FakeScriptedSearch([hit("https://a.test")])

    result = MergedSearch(
        [TimedSearch("quick", quick, LONG, LONG), TimedSearch("late", late, SHORT, SHORT)]
    ).search(["q"])

    assert urls(result.hits) == ["https://a.test"]
    assert result.failed == ("late",)


def test_a_part_stops_asking_at_its_own_time_or_at_the_deadline_if_that_is_sooner() -> None:
    inner = FakeScriptedSearch()
    search = MergedSearch([TimedSearch("part", inner, LONG, LONG)])
    now = time.monotonic()

    search.search(["q"])
    search.search(["q"], deadline=now + 1)

    own, given = inner.deadlines
    assert own is not None
    assert own >= now + LONG.total_seconds()
    assert given == now + 1
