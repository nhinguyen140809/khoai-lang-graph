"""Who speaks in the pages that a search found, and what the search loop does with it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import (
    SEARCH_TOOL,
    SearchSetup,
    run_search_loop,
)
from khoailanggraph.modules.workflow.requirements_graph.research.page_grading import (
    Voice,
    voices_of,
)
from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ChatMessage,
    ToolCall,
    ToolResult,
)
from support.fake_model_client import FakeModelClient
from support.run_context import AGENT_LIMITS
from support.search import FakeScriptedSearch, hit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

POST = hit("https://a.test", "I book a room every week, and it is often EMPTY\nwhen I walk by.")


def _label(voice: str, quote: str = "", *, on_topic: bool = True) -> dict[str, object]:
    return {"number": 1, "on_topic": on_topic, "voice": voice, "quote": quote}


def _labels(*labels: dict[str, object]) -> AssistantMessage:
    return AssistantMessage(text="", tool_calls=(ToolCall("1", "PageLabels", {"pages": labels}),))


def _voice(reply: AssistantMessage) -> Voice:
    return voices_of(lambda _: reply, "An app.", "rooms", [POST], AGENT_LIMITS)[0]


@pytest.mark.parametrize(
    ("quote", "voice"),
    [
        ("it is often empty when I walk by", Voice.FIRST_HAND),
        ("the rooms are never free for us", Voice.UNKNOWN),
        ("often empty", Voice.UNKNOWN),
        ("", Voice.UNKNOWN),
    ],
)
def test_a_voice_counts_only_with_words_of_the_page(quote: str, voice: Voice) -> None:
    assert _voice(_labels(_label("first_hand", quote))) == voice


def test_a_page_without_a_voice_needs_no_quote() -> None:
    assert _voice(_labels(_label("none"))) == Voice.NONE


def test_a_voice_that_is_not_about_the_study_is_off_topic() -> None:
    label = _label("first_hand", "I book a room", on_topic=False)

    assert _voice(_labels(label)) == Voice.OFF_TOPIC


@pytest.mark.parametrize(
    "reply",
    [
        AssistantMessage(text="Page 1 is fine."),
        _labels(_label("loud")),
        _labels(),
    ],
    ids=["no call", "unknown label", "no label"],
)
def test_an_output_that_cannot_be_used_leaves_the_page_unknown(reply: AssistantMessage) -> None:
    assert _voice(reply) == Voice.UNKNOWN


def test_no_page_asks_no_model() -> None:
    def chat(_: list[ChatMessage]) -> AssistantMessage:
        raise AssertionError

    assert voices_of(chat, "An app.", "rooms", [], AGENT_LIMITS) == []


def _searched(voices: Mapping[str, Voice]) -> tuple[list[str], str]:
    """The pages in the order the loop returns them, and what the agent read about them."""
    call = ToolCall("1", SEARCH_TOOL, {"query": "rooms"})
    chat = FakeModelClient(
        AssistantMessage(text="", tool_calls=(call,)), AssistantMessage(text="Done.")
    )

    def grade(_query: str, pages: Sequence[Mapping[str, object]]) -> list[Voice]:
        return [voices[str(page["url"])] for page in pages]

    search = FakeScriptedSearch([hit(url) for url in voices])
    pages = run_search_loop(chat, SearchSetup(search.search, AGENT_LIMITS, grade=grade), [])
    told = next(message for message in chat.read[-1] if isinstance(message, ToolResult))
    return [page["url"] for page in pages], told.text


def test_a_study_and_a_post_keep_the_order_of_the_search() -> None:
    order, _ = _searched(
        {"https://study.test": Voice.REPORTED, "https://post.test": Voice.FIRST_HAND}
    )

    assert order == ["https://study.test", "https://post.test"]


def test_pages_where_people_speak_come_first_and_none_is_lost() -> None:
    order, told = _searched(
        {
            "https://off.test": Voice.OFF_TOPIC,
            "https://rules.test": Voice.NONE,
            "https://news.test": Voice.REPORTED,
            "https://post.test": Voice.FIRST_HAND,
        }
    )

    assert order == [
        "https://news.test",
        "https://post.test",
        "https://rules.test",
        "https://off.test",
    ]
    assert "https://post.test | the people speak" in told
    assert "None of them" not in told


def test_the_agent_is_told_when_nobody_speaks() -> None:
    _, told = _searched({"https://rules.test": Voice.NONE})

    assert "None of them lets the people speak" in told
