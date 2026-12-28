"""The agent that works with tools hands in its work, or fails its step when it never does."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.ports import RunLimitError
from khoailanggraph.modules.workflow.application.step_agents import ToolLoopAgent, ToolLoopSettings
from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ToolCall, UserMessage
from khoailanggraph.shared.agents.loop import HandInWords, LoopLimits, LoopWords
from khoailanggraph.shared.agents.tools import write_tool
from khoailanggraph.shared.types.errors import ErrorCode
from support.fake_model_client import FakeModelClient

WORDS = LoopWords(
    refused=lambda issues: f"refused {issues[0].path}",
    unknown_tool=lambda names: f"use {'/'.join(names)}",
    no_calls_left="no calls left",
    hand_in=HandInWords(after_errors="fix the errors first", again="handed in already"),
)
LIMITS = LoopLimits(max_turns=3, max_tool_calls=5)


class Submit(BaseModel):
    """Hand in the work."""

    summary: str


def _agent(model: FakeModelClient) -> ToolLoopAgent[Submit]:
    submit = write_tool(Submit, ends_loop=True)(lambda _: "handed in")
    return ToolLoopAgent(model, ToolLoopSettings([submit], LIMITS, WORDS), Submit)


def test_the_work_that_the_model_hands_in_is_the_result() -> None:
    call = ToolCall(id="1", name="Submit", arguments={"summary": "Three needs found."})
    model = FakeModelClient(AssistantMessage(text="", tool_calls=(call,)))

    submission = _agent(model).hand_in([UserMessage("Analyse.")])

    assert submission == Submit(summary="Three needs found.")
    assert model.tools_read == [["Submit"]]


def test_a_loop_that_ends_without_the_work_fails_the_step() -> None:
    with pytest.raises(RunLimitError) as raised:
        _agent(FakeModelClient(AssistantMessage(text="done"))).hand_in([UserMessage("Analyse.")])

    assert raised.value.code is ErrorCode.OUTPUT_INVALID
