"""The search of a run as the settings describe it: which sources it asks, and its times."""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.tools.document_search import make_document_search, search_time
from support.settings import make_settings

if TYPE_CHECKING:
    from khoailanggraph.settings import Settings
    from khoailanggraph.shared.search.contract import DocumentSearch

TIMES = make_settings(
    research_academic_ratio=0.5,
    research_min_academic_time=timedelta(seconds=5),
    research_min_web_time=timedelta(seconds=1),
    research_join_margin=timedelta(seconds=5),
    research_last_request_margin=timedelta(seconds=2),
    academic_timeout=timedelta(seconds=10),
).research


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The hosts that were asked, in no fixed order; each one refuses."""
    hosts: list[str] = []

    def refuse(_reader: HttpReader, request: urllib.request.Request, **_: object) -> bytes:
        hosts.append(urllib.parse.urlparse(request.full_url).netloc)
        raise urllib.error.URLError("refused")  # noqa: EM101 - the reason does not matter

    monkeypatch.setattr(HttpReader, "read", refuse)
    return hosts


def _settings(**values: object) -> Settings:
    return make_settings(**{"tavily_api_key": None, "academic_search_enabled": False, **values})


def _search_of(settings: Settings) -> DocumentSearch:
    """The search that a run of these settings uses."""
    return make_document_search(settings.research, settings.runs.tool_timeout)


def test_without_a_key_wikipedia_then_duckduckgo_are_asked(asked: list[str]) -> None:
    assert _search_of(_settings()).search(["q"]) == []
    assert asked == ["en.wikipedia.org", "html.duckduckgo.com"]


def test_with_a_key_only_tavily_is_asked_and_its_failure_is_not_hidden(asked: list[str]) -> None:
    with pytest.raises(urllib.error.URLError):
        _search_of(_settings(tavily_api_key="key")).search(["q"])
    assert asked == ["api.tavily.com"]


def test_the_academic_sources_are_asked_next_to_the_web(asked: list[str]) -> None:
    _search_of(_settings(academic_search_enabled=True)).search(["q"])

    assert {"api.openalex.org", "export.arxiv.org", "en.wikipedia.org"} <= set(asked)


def test_a_search_for_a_forum_goes_past_wikipedia(monkeypatch: pytest.MonkeyPatch) -> None:
    link = "//duckduckgo.com/l/?uddg=https%3A%2F%2Freddit.com%2Fr%2Frooms"
    snippet = "s" * 300

    def answer(_reader: HttpReader, request: urllib.request.Request, **_: object) -> bytes:
        if "wikipedia" in request.full_url:
            return b'{"query": {"search": [{"title": "Room", "snippet": "a room"}]}}'
        return (
            f'<a class="result__a" href="{link}">Rooms</a><a class="result__snippet">{snippet}</a>'
        ).encode()

    monkeypatch.setattr(HttpReader, "read", answer)

    hits = _search_of(_settings()).search(["q"], {"allowed_domains": ["reddit.com"]})

    assert [hit["url"] for hit in hits] == ["https://reddit.com/r/rooms"]


def test_the_web_part_ends_in_time_to_join_the_hits() -> None:
    time = search_time(timedelta(seconds=60), TIMES)

    assert time.web == timedelta(seconds=55)
    assert time.academic == timedelta(seconds=30), "half of the call"
    assert time.academic_end == timedelta(seconds=42), "a request that started last may end"


def test_a_short_call_still_leaves_time_for_each_part() -> None:
    time = search_time(timedelta(seconds=2), TIMES)

    assert (time.web, time.academic) == (timedelta(seconds=1), timedelta(seconds=5))
