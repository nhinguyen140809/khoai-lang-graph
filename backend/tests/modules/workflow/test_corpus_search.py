"""The search tool of the corpus builder and the loop in which the agent uses it."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import (
    SEARCH_TOOL,
    SearchSetup,
    SearchWeb,
    run_search_loop,
    search_tool,
)
from khoailanggraph.modules.workflow.requirements_graph.research.document_kinds import KINDS
from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ToolCall,
    ToolResult,
)
from khoailanggraph.shared.search.contract import SearchResult
from support.fake_model_client import FakeModelClient
from support.run_context import AGENT_LIMITS
from support.search import FakeScriptedSearch, hit

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.agents.middleware.narration import LoopNote
    from khoailanggraph.shared.search.contract import SearchHit

PAGE: SearchHit = {
    "title": "T",
    "url": "https://a.test/1",
    "publisher": "a.test",
    "year": "",
    "text": "Words.",
}


def _call(call_id: str, **args: Any) -> ToolCall:
    return ToolCall(call_id, SEARCH_TOOL, args)


def test_the_tool_tells_the_agent_how_to_search_and_lists_the_kinds() -> None:
    schema = search_tool(AGENT_LIMITS.corpus_search_max_searches).model_json_schema()

    assert "Search for voices, not for rules" in schema["description"]
    assert set(schema["properties"]) == {
        "query",
        "source_type",
        "preferred_domains",
        "blocked_domains",
    }
    assert "forum_thread" in str(schema["properties"]["source_type"])


def test_every_kind_of_the_definition_has_a_place_to_search() -> None:
    kinds = {
        entry["key"]
        for entry in workflow_definition.latest_definition().documents.value_lists()["source_type"]
    }

    assert kinds - {"other"} == set(KINDS)


def test_a_call_that_breaks_the_schema_is_refused() -> None:
    for args in ({"query": "ab"}, {"query": "valid words", "source_type": "rumor"}):
        try:
            SearchWeb.model_validate(args)
        except ValidationError:
            continue
        raise AssertionError(args)


def test_the_agent_searches_until_it_calls_no_tool_and_every_page_counts_once() -> None:
    searches: list[tuple[Any, ...]] = []

    def search(*args: Any) -> SearchResult:
        searches.append(args)
        return SearchResult([PAGE])

    chat = FakeModelClient(
        AssistantMessage(text="", tool_calls=(_call("1", query="students room complaints"),)),
        AssistantMessage(
            text="",
            tool_calls=(_call("2", query="staff survey", source_type="survey"),),
        ),
        AssistantMessage(text="Enough."),
    )
    told: list[LoopNote] = []

    pages = run_search_loop(chat, SearchSetup(search, AGENT_LIMITS, notes=told.extend), [])

    assert [page["url"] for page in pages] == ["https://a.test/1"]
    assert [note.as_json() for note in told] == [
        {"kind": "tool", "tool": SEARCH_TOOL, "text": "students room complaints"},
        {"kind": "tool", "tool": SEARCH_TOOL, "text": "staff survey"},
    ]
    assert searches[0] == (["students room complaints"],)
    assert searches[1] == (["staff survey"], {"route": "survey"})
    assert pages[0].get("searched_as") is None
    assert [len(read) for read in chat.read] == [0, 2, 4]


def test_the_searches_of_one_turn_run_at_once_and_each_page_gets_its_own_id() -> None:
    started = threading.Barrier(3, timeout=5)

    def search(queries: Sequence[str], _options: object = None, /) -> SearchResult:
        # Each search waits until the three of its turn have started: they run at the same time.
        started.wait()
        return SearchResult([{**PAGE, "url": f"https://a.test/{queries[0]}"}, PAGE])

    chat = FakeModelClient(
        AssistantMessage(
            text="", tool_calls=tuple(_call(str(n), query=f"query {n}") for n in range(1, 4))
        ),
        AssistantMessage(text="Enough."),
    )

    pages = run_search_loop(chat, SearchSetup(search, AGENT_LIMITS), [])

    assert len(pages) == len({page["url"] for page in pages}) == 4
    assert sorted(str(page.get("hit_id")) for page in pages) == ["H1", "H2", "H3", "H4"]


def test_a_kind_goes_to_the_search_and_marks_the_pages_it_found() -> None:
    chat = FakeModelClient(
        AssistantMessage(
            text="",
            tool_calls=(
                _call(
                    "1",
                    query="room booking",
                    source_type="forum_thread",
                    preferred_domains=["quora.com"],
                ),
            ),
        ),
        AssistantMessage(text="Done."),
    )
    search = FakeScriptedSearch([PAGE])

    pages = run_search_loop(chat, SearchSetup(search.search, AGENT_LIMITS), [])

    assert search.asked == [
        (["room booking"], {"route": "forum_thread", "preferred_domains": ["quora.com"]})
    ]
    assert pages == [{**PAGE, "hit_id": "H1", "searched_as": "forum_thread"}]


def _told(search: FakeScriptedSearch) -> str:
    """What the agent reads after one search."""
    chat = FakeModelClient(
        AssistantMessage(text="", tool_calls=(_call("1", query="rooms"),)),
        AssistantMessage(text=""),
    )
    run_search_loop(chat, SearchSetup(search.search, AGENT_LIMITS), [])
    (result,) = [message for message in chat.read[-1] if isinstance(message, ToolResult)]
    return result.text


def test_the_agent_reads_which_sources_did_not_respond() -> None:
    text = _told(FakeScriptedSearch([PAGE], failed=("Tavily",)))

    assert "did not answer: Tavily" in text
    assert "https://a.test/1" in text


def test_the_agent_reads_what_to_do_when_nothing_was_found() -> None:
    text = _told(FakeScriptedSearch())

    assert "Try other words" in text
    assert "did not answer" not in text


def test_the_agent_reads_that_more_pages_were_found_than_it_is_shown() -> None:
    pages = [hit(f"https://a.test/{number}") for number in range(9)]

    assert "The first 8 are shown" in _told(FakeScriptedSearch(pages))


def test_the_agent_gets_the_error_of_a_bad_call_and_the_loop_is_bounded() -> None:
    def search(*_: Any) -> SearchResult:
        return SearchResult([])

    chat = FakeModelClient(
        *[
            AssistantMessage(text="", tool_calls=(_call(str(index), query="x"),))
            for index in range(AGENT_LIMITS.corpus_search_max_rounds)
        ]
    )

    assert run_search_loop(chat, SearchSetup(search, AGENT_LIMITS), []) == []
    assert chat.replies == []


def test_the_search_tool_is_one_that_the_definition_lists() -> None:
    assert SEARCH_TOOL in workflow_definition.latest_definition().agent_tools.tools()


def test_the_description_of_the_tool_says_the_limit_of_the_config() -> None:
    limits = AGENT_LIMITS.model_copy(update={"corpus_search_max_searches": 4})

    description = search_tool(limits.corpus_search_max_searches).__doc__ or ""

    assert description.startswith("Search the web, academic papers")
    assert description.endswith("You have at most 4 searches.")
