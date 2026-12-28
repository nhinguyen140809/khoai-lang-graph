"""The size of the conversation of a loop: long tool results are cut, older ones are cleared."""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ChatMessage,
    ToolCall,
    ToolResult,
    UserMessage,
)
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.agents.middleware.loop_context import (
    LoopContext,
    LoopContextLimits,
    LoopContextWords,
)
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.agents.tools import read_tool
from khoailanggraph.shared.observability.tracing import OpenSpan, span
from support.fake_model_client import FakeModelClient
from support.traces import kept_spans, named

# One character a token, so that the sizes of the tests read as lengths.
CHARACTERS = TokenEstimator(chars_per_token=1)
WORDS = LoopContextWords(
    result_cut=lambda shown, total: f"[cut: {shown} of {total}]",
    result_cleared=lambda name, arguments: f"[read {name} {json.dumps(arguments)}]",
)
LOOP_WORDS = LoopWords(
    refused=lambda _: "refused", unknown_tool=lambda _: "unknown", no_calls_left="no"
)


class Read(BaseModel):
    """Read a page."""

    page: str


def _read(page: str, call_id: str) -> AssistantMessage:
    return AssistantMessage(text="", tool_calls=(ToolCall(call_id, "Read", {"page": page}),))


def _texts(messages: list[ChatMessage]) -> list[str]:
    return [message.text for message in messages if isinstance(message, ToolResult)]


def _run(model: FakeModelClient, pages: dict[str, str], **limits: int) -> None:
    tool = read_tool(Read)(lambda args: pages[args.page])
    context = LoopContext(LoopContextLimits(**limits), WORDS, CHARACTERS)
    loop = AgentLoop(model, [tool], LoopLimits(5, 5), LOOP_WORDS, keeping=LoopKeeping(context))
    loop.run([UserMessage("go")])


def test_a_result_within_its_limit_is_kept_whole() -> None:
    model = FakeModelClient(_read("a", "1"), AssistantMessage(text="done"))

    _run(model, {"a": "x" * 10}, result_max_tokens=10)

    assert _texts(model.read[1]) == ["x" * 10]


def test_a_long_result_keeps_its_start_and_says_how_much_is_left_out() -> None:
    model = FakeModelClient(_read("a", "1"), AssistantMessage(text="done"))

    _run(model, {"a": "abcdefghij"}, result_max_tokens=4)

    assert _texts(model.read[1]) == ["abcd\n\n[cut: 4 of 10]"]


def test_below_the_threshold_nothing_is_cleared() -> None:
    model = FakeModelClient(_read("a", "1"), _read("b", "2"), AssistantMessage(text="done"))

    _run(model, {"a": "page a", "b": "page b"}, clear_above_tokens=1_000)

    assert _texts(model.read[2]) == ["page a", "page b"]


def test_above_the_threshold_every_result_before_the_last_reply_names_its_call() -> None:
    long_page = "x" * 100
    model = FakeModelClient(
        _read("a", "1"), _read("b", "2"), _read("c", "3"), AssistantMessage(text="done")
    )

    _run(model, {"a": long_page, "b": long_page, "c": long_page}, clear_above_tokens=150)

    assert _texts(model.read[2]) == ['[read Read {"page": "a"}]', long_page]
    assert _texts(model.read[3]) == [
        '[read Read {"page": "a"}]',
        '[read Read {"page": "b"}]',
        long_page,
    ]
    assert isinstance(model.read[2][1], AssistantMessage), "the calls of the model stay"


def test_a_result_shorter_than_its_line_stays() -> None:
    model = FakeModelClient(_read("a", "1"), _read("b", "2"), AssistantMessage(text="done"))

    _run(model, {"a": "ok", "b": "x" * 100}, clear_above_tokens=10)

    assert _texts(model.read[2])[0] == "ok"


def test_a_clearing_is_an_event_of_the_open_span() -> None:
    model = FakeModelClient(_read("a", "1"), _read("b", "2"), AssistantMessage(text="done"))

    with kept_spans() as spans:
        with span("step", {}, span_type=OpenSpan):
            _run(model, {"a": "x" * 100, "b": "y"}, clear_above_tokens=50)
        events = named(spans, "step")[0].events

    (event,) = [event for event in events if event.name == "loop_context_cleared"]
    assert dict(event.attributes or {})["khoai.loop_context.cleared_results"] == 1


@pytest.mark.parametrize("limits", [{"result_max_tokens": 0}, {"clear_above_tokens": -1}])
def test_a_limit_is_above_zero(limits: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="above 0"):
        LoopContextLimits(**limits)
