"""The search of a run as the settings describe it: which sources it asks, and its times."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.composition.document_search import make_document_search, search_time
from khoailanggraph.modules.workflow.requirements_graph.research.document_kinds import KINDS
from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.shared.search.query_language import language_of
from khoailanggraph.shared.texts.language import Language
from support.settings import make_settings

if TYPE_CHECKING:
    from khoailanggraph.composition.settings import Settings
    from khoailanggraph.shared.search.contract import DocumentSearch

TIMES = make_settings(
    research_specialist_ratio=0.5,
    research_min_specialist_time=timedelta(seconds=5),
    research_min_web_time=timedelta(seconds=1),
    research_join_margin=timedelta(seconds=5),
    research_last_request_margin=timedelta(seconds=2),
).research
PAPERS = {"api.openalex.org", "export.arxiv.org"}
COMMUNITIES = {"api.stackexchange.com", "hn.algolia.com"}
KEYLESS_WEB = ["html.duckduckgo.com", "en.wikipedia.org"]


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
    return make_settings(**{"tavily_api_key": None, **values})


def _search_of(settings: Settings) -> DocumentSearch:
    """The search that a run of these settings uses."""
    return make_document_search(settings.research, settings.runs.tool_timeout)


def test_without_a_key_duckduckgo_is_asked_before_wikipedia(asked: list[str]) -> None:
    result = _search_of(_settings()).search(["q"], {"route": "news"})

    assert result.hits == []
    assert result.failed == ("DuckDuckGo", "Wikipedia")
    assert asked == KEYLESS_WEB


def test_the_sources_without_a_key_stand_in_when_tavily_fails(asked: list[str]) -> None:
    result = _search_of(_settings(tavily_api_key="key")).search(["q"], {"route": "news"})

    assert asked == ["api.tavily.com", *KEYLESS_WEB]
    assert "Tavily" in result.failed


@pytest.mark.parametrize(
    ("kind", "specialists"),
    [("study", PAPERS), ("forum_thread", COMMUNITIES), ("news", set()), ("", PAPERS | COMMUNITIES)],
)
def test_a_kind_decides_which_sources_are_asked(
    asked: list[str], kind: str, specialists: set[str]
) -> None:
    _search_of(_settings()).search(["q"], {"route": kind})

    assert set(asked) == {*KEYLESS_WEB, *specialists}


def test_a_group_that_is_switched_off_is_not_asked(asked: list[str]) -> None:
    settings = _settings(academic_search_enabled=False, community_search_enabled=False)

    for kind in KINDS:
        _search_of(settings).search(["q"], {"route": kind})

    assert set(asked) == set(KEYLESS_WEB)


def test_only_the_web_gets_the_words_and_the_sites_of_a_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: dict[str, str] = {}

    def keep(_reader: HttpReader, request: urllib.request.Request, **_: object) -> bytes:
        address = urllib.parse.urlparse(request.full_url)
        sent[address.netloc] = (
            sent.get(address.netloc, "") + address.query + str(request.data or "")
        )
        if address.netloc == "api.openalex.org":
            return (
                b'{"results": [{"title": "T", "doi": "https://doi.org/1",'
                b' "abstract_inverted_index": {"Rooms": [0]}}]}'
            )
        return b"{}"

    monkeypatch.setattr(HttpReader, "read", keep)

    result = _search_of(_settings(tavily_api_key="key")).search(
        ["library rooms"], {"route": "study", "preferred_domains": ["researchgate.net"]}
    )

    assert "library rooms study findings" in sent["api.tavily.com"]
    assert "researchgate.net" in sent["api.tavily.com"]
    assert "findings" not in sent["api.openalex.org"]
    assert [hit["url"] for hit in result.hits] == ["https://doi.org/1"]


@pytest.fixture
def tavily(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """What Tavily was asked, in no fixed order; every source finds nothing."""
    sent: list[dict[str, object]] = []

    def keep(_reader: HttpReader, request: urllib.request.Request, **_: object) -> bytes:
        if "tavily" in request.full_url:
            assert isinstance(request.data, bytes)
            sent.append(json.loads(request.data))
        return b"{}"

    monkeypatch.setattr(HttpReader, "read", keep)
    return sent


@pytest.mark.parametrize(
    ("query", "language"), [("late trains", Language.EN), ("tàu trễ", Language.VI)]
)
def test_the_sites_of_the_language_are_searched_next_to_the_whole_web(
    tavily: list[dict[str, object]], query: str, language: Language
) -> None:
    _search_of(_settings(tavily_api_key="key")).search([query], {"route": "forum_thread"})

    hints = KINDS["forum_thread"].hints[language]
    asked = {str(body["query"]): body.get("include_domains") for body in tavily}
    assert asked == {query: [*hints.sites], f"{query} {hints.words}": None}


def test_a_site_that_the_agent_prefers_is_a_hint_and_not_a_limit(
    tavily: list[dict[str, object]],
) -> None:
    _search_of(_settings(tavily_api_key="key")).search(
        ["late trains"], {"route": "news", "preferred_domains": ["a.test"]}
    )

    assert sorted(str(body.get("include_domains")) for body in tavily) == ["None", "['a.test']"]


@pytest.mark.parametrize(
    ("query", "language"),
    [
        ("chăm sóc cha mẹ già", Language.VI),
        ("người cao tuổi", Language.VI),
        ("café owners in São Paulo", Language.EN),
        ("cham soc cha me", Language.EN),
    ],
)
def test_the_language_of_a_query_is_told_by_its_letters(query: str, language: Language) -> None:
    assert language_of(query) == language


def test_the_groups_end_in_time_to_join_the_hits() -> None:
    time = search_time(timedelta(seconds=60), TIMES)

    assert time.specialist == timedelta(seconds=30), "half of the call"
    assert time.web == timedelta(seconds=53)
    assert time.end == timedelta(seconds=55)


def test_a_short_call_still_leaves_time_for_each_group() -> None:
    time = search_time(timedelta(seconds=2), TIMES)

    assert (time.web, time.specialist) == (timedelta(seconds=1), timedelta(seconds=5))
