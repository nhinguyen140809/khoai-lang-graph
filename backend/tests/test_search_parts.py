"""The parts that every source shares: the loop over queries, the filter, the page texts, the
fallback and the searches side by side."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.shared.search.combinations import FallbackSearch, MergedSearch, SearchPart
from khoailanggraph.shared.search.engine_search import EngineSearch
from khoailanggraph.shared.search.search_decorators import DomainFilterDecorator, PageTextDecorator
from support.search import FakeScriptedSearch, hit, urls

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions

LONG = timedelta(seconds=5)
SHORT = timedelta(milliseconds=50)


class FakeEchoEngine:
    """Finds one page named after the query, and the same page for all; fails for `bad`."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def find(self, query: str, _options: SearchOptions, _deadline: float | None) -> list[SearchHit]:
        self.asked.append(query)
        if query == "bad":
            raise ConnectionError
        return [hit(f"https://{query}.test"), hit("https://same.test")]


def test_every_query_is_asked_with_a_pause_and_a_url_counts_once() -> None:
    pauses: list[float] = []
    engine = FakeEchoEngine()
    search = EngineSearch(engine, pause=timedelta(milliseconds=20), sleep=pauses.append)

    hits = search.search(["a", " ", "b"])

    assert urls(hits) == ["https://a.test", "https://same.test", "https://b.test"]
    assert engine.asked == ["a", "b"], "an empty query is not asked"
    assert pauses == [0.02]


def test_a_query_that_fails_is_skipped_only_where_that_is_allowed() -> None:
    skipping = EngineSearch(FakeEchoEngine(), skips_failures=True)
    assert urls(skipping.search(["bad", "b"])) == ["https://b.test", "https://same.test"]

    with pytest.raises(ConnectionError):
        EngineSearch(FakeEchoEngine()).search(["bad", "b"])


def test_no_query_is_asked_after_the_deadline() -> None:
    engine = FakeEchoEngine()

    assert EngineSearch(engine).search(["a"], deadline=time.monotonic() - 1) == []
    assert engine.asked == []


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

    assert urls(DomainFilterDecorator(inner).search(["q"], options)) == expected


class FakePages:
    """Every page reads the same, but one cannot be read."""

    def read_page(self, found: SearchHit) -> str:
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

    hits = PageTextDecorator(inner, FakePages(), max_pages=3, enough_chars=5).search(["q"])

    assert [found["text"] for found in hits] == ["the whole page", "long enough", "x", "x"]


def test_a_fallback_asks_the_next_search_only_when_the_first_finds_nothing() -> None:
    first, second = (
        FakeScriptedSearch([hit("https://a.test")]),
        FakeScriptedSearch([hit("https://b.test")]),
    )

    assert urls(FallbackSearch([first, second]).search(["q"])) == ["https://a.test"]
    assert second.deadlines == []
    assert urls(FallbackSearch([FakeScriptedSearch(), second]).search(["q"])) == ["https://b.test"]
    assert FallbackSearch([FakeScriptedSearch()]).search(["q"]) == []


def test_merged_hits_keep_the_order_of_the_parts_and_each_url_once() -> None:
    slow = FakeScriptedSearch([hit("https://a.test", "first")], takes=0.05)
    quick = FakeScriptedSearch([hit("https://a.test", "second"), hit("https://b.test")])

    hits = MergedSearch([SearchPart(slow, LONG), SearchPart(quick, LONG)]).search(["q"])

    assert urls(hits) == ["https://a.test", "https://b.test"]
    assert hits[0]["text"] == "first"


def test_a_late_part_is_left_out_unless_it_is_required() -> None:
    late = FakeScriptedSearch([hit("https://late.test")], takes=0.3)
    quick = SearchPart(FakeScriptedSearch([hit("https://a.test")]), LONG)

    assert urls(MergedSearch([quick, SearchPart(late, SHORT)]).search(["q"])) == ["https://a.test"]
    with pytest.raises(TimeoutError):
        MergedSearch([quick, SearchPart(late, SHORT, is_required=True)]).search(["q"])


def test_a_part_stops_asking_at_its_own_time_or_at_the_deadline_if_that_is_sooner() -> None:
    inner = FakeScriptedSearch()
    search = MergedSearch([SearchPart(inner, LONG, ask=LONG)])
    now = time.monotonic()

    search.search(["q"])
    search.search(["q"], deadline=now + 1)

    own, given = inner.deadlines
    assert own is not None
    assert own >= now + LONG.total_seconds()
    assert given == now + 1
