"""The search tool of the corpus builder and the loop in which the agent uses it."""

from __future__ import annotations

from http.client import RemoteDisconnected
from typing import Any
from unittest.mock import patch

from langchain_core.messages import AIMessage
from pydantic import ValidationError

from khoailanggraph.agents.requirements_engineering import corpus_search
from khoailanggraph.agents.requirements_engineering import definition as workflow_definition
from khoailanggraph.agents.requirements_engineering.corpus_search import (
    SEARCH_TOOL,
    SEARCH_TOOL_DESCRIPTION,
    SearchWeb,
    note_of,
    run_search_loop,
)
from khoailanggraph.tools import research

PAGE = {"title": "T", "url": "https://a.test/1", "publisher": "a.test", "text": "Words."}


def _call(call_id: str, **args: Any) -> dict[str, Any]:
    return {"name": "SearchWeb", "args": args, "id": call_id}


class Script:
    """A model that answers with the given messages in turn."""

    def __init__(self, *replies: AIMessage) -> None:
        self.replies = list(replies)
        self.seen: list[int] = []

    def __call__(self, messages: list[Any]) -> AIMessage:
        self.seen.append(len(messages))
        return self.replies.pop(0)


def test_the_tool_tells_the_agent_how_to_search_and_lists_the_kinds() -> None:
    schema = SearchWeb.model_json_schema()

    assert "Search for voices, not for rules" in schema["description"]
    assert set(schema["properties"]) == {
        "query",
        "note",
        "source_type",
        "allowed_domains",
        "blocked_domains",
        "news",
        "max_results",
    }
    assert "forum_thread" in str(schema["properties"]["source_type"])


def test_the_agent_is_told_to_name_the_places_where_people_talk() -> None:
    """A plain query returns pages that organizations wrote about themselves, so the task and the
    tool both ask the agent to name sites in `allowed_domains` for the voices of people."""
    assert "allowed_domains" in corpus_search.SEARCH_TASK
    assert "reddit.com" in SEARCH_TOOL_DESCRIPTION
    assert "allowed_domains" in SearchWeb.model_json_schema()["properties"]


def test_a_call_that_breaks_the_schema_is_refused() -> None:
    for args in ({"query": "ab"}, {"query": "valid words", "max_results": 50}):
        try:
            SearchWeb.model_validate(args)
        except ValidationError:
            continue
        raise AssertionError(args)


def test_the_agent_searches_until_it_calls_no_tool_and_every_page_counts_once() -> None:
    searches: list[tuple[Any, ...]] = []

    def search(*args: Any) -> list[dict[str, Any]]:
        searches.append(args)
        return [dict(PAGE)]

    chat = Script(
        AIMessage(content="", tool_calls=[_call("1", query="students room complaints")]),
        AIMessage(
            content="",
            tool_calls=[
                _call(
                    "2",
                    query="staff survey",
                    source_type="survey",
                    news=True,
                    note="Checking what the librarians say about the load.",
                )
            ],
        ),
        AIMessage(content="Enough."),
    )
    told: list[dict[str, str]] = []

    pages = run_search_loop(chat, search, [], on_search=told.append)

    assert [page["url"] for page in pages] == ["https://a.test/1"]
    assert told == [
        {"kind": "tool", "tool": "search", "text": "Searching: students room complaints"},
        {
            "kind": "tool",
            "tool": "search",
            "text": "Checking what the librarians say about the load.",
        },
    ]
    assert searches[0] == (["students room complaints"],)
    assert searches[1] == (["staff survey"], {"news": True})
    assert pages[0].get("searched_as") is None
    assert chat.seen == [0, 2, 4]


def test_a_kind_marks_the_pages_it_found_and_adds_its_words() -> None:
    chat = Script(
        AIMessage(
            content="", tool_calls=[_call("1", query="room booking", source_type="forum_thread")]
        ),
        AIMessage(content="Done."),
    )
    queries: list[str] = []

    def search(batch: list[str], *_: Any) -> list[dict[str, Any]]:
        queries.extend(batch)
        return [dict(PAGE)]

    pages = run_search_loop(chat, search, [])

    assert queries == ["room booking forum discussion"]
    assert pages[0]["searched_as"] == "forum_thread"


def test_the_agent_gets_the_error_of_a_bad_call_and_the_loop_is_bounded() -> None:
    def search(*_: Any) -> list[dict[str, Any]]:
        return []

    chat = Script(
        *[
            AIMessage(content="", tool_calls=[_call(str(index), query="x")])
            for index in range(corpus_search.MAX_ROUNDS)
        ]
    )

    assert run_search_loop(chat, search, []) == []
    assert chat.replies == []


def test_the_search_note_names_a_tool_that_the_definition_lists() -> None:
    note = note_of("Checking how students talk about rooms.", "students rooms")

    assert note["kind"] == "tool"
    assert note["tool"] == SEARCH_TOOL
    assert SEARCH_TOOL in workflow_definition.tools()


def test_the_description_of_the_tool_is_read_from_its_file() -> None:
    assert SEARCH_TOOL_DESCRIPTION.startswith("Search the web and academic papers")
    assert SEARCH_TOOL_DESCRIPTION.endswith("You have at most six rounds.")


def test_the_agent_is_told_which_pages_cannot_be_read() -> None:
    """Real runs spent most of their searches on a site that gives only snippets, as the agent
    read a snippet like the start of a page."""
    read = {**PAGE, "url": "https://a.test/read", "text": "Words. " * 100}
    snippet = {**PAGE, "url": "https://b.test/thin", "text": "One sentence."}
    chat = Script(
        AIMessage(content="", tool_calls=[_call("1", query="students room complaints")]),
        AIMessage(content="Enough."),
    )
    messages: list[Any] = []

    run_search_loop(chat, lambda *_: [dict(read), dict(snippet)], messages)

    answer = str(messages[-1].content)
    assert "Pages found so far that can be read: 1." in answer
    assert f"https://b.test/thin {corpus_search.UNREADABLE}" in answer
    assert f"https://a.test/read {corpus_search.UNREADABLE}" not in answer


def test_a_second_search_is_told_why_nothing_was_kept() -> None:
    first = corpus_search.task_messages("An app.", "{}", 4)
    again = corpus_search.task_messages("An app.", "{}", 4, "Every page is about another topic.")

    assert "no page was kept" not in str(first[-1].content)
    assert "Every page is about another topic." in str(again[-1].content)


def test_a_search_that_fails_is_skipped_and_the_agent_searches_on() -> None:
    """A real run was lost to one connection that the other side closed."""
    chat = Script(
        AIMessage(content="", tool_calls=[_call("1", query="students room complaints")]),
        AIMessage(content="", tool_calls=[_call("2", query="staff survey")]),
        AIMessage(content="Enough."),
    )
    replies: list[Exception | None] = [RemoteDisconnected("closed without response"), None]
    told: list[dict[str, str]] = []
    messages: list[Any] = []

    def search(*_: Any) -> list[dict[str, Any]]:
        if (error := replies.pop(0)) is not None:
            raise error
        return [dict(PAGE)]

    pages = run_search_loop(chat, search, messages, on_search=told.append)

    assert [page["url"] for page in pages] == ["https://a.test/1"]
    assert any("A search failed and was skipped" in note["text"] for note in told)
    assert "Search again." in str(messages[1].content)


def test_a_page_whose_connection_is_closed_keeps_its_snippet() -> None:
    hit = {**PAGE, "text": "One sentence."}

    with patch("urllib.request.urlopen", side_effect=RemoteDisconnected("closed")):
        found = research.read_thin_pages([dict(hit)])

    assert found == [hit]
