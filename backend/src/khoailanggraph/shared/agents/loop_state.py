"""The state of an agent loop beyond its conversation, and what the middleware reads of it."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, NotRequired

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.library_messages import DONE_STATUS

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from langchain_core.messages import AnyMessage


class StopReason(StrEnum):
    """Why a loop ended."""

    # The model answered without calling a tool.
    ANSWERED = "answered"
    # A tool that ends the loop accepted the work.
    FINISHED = "finished"
    MAX_TURNS = "max_turns"
    MAX_TOOL_CALLS = "max_tool_calls"


class LoopState(AgentState[BaseModel]):
    """The conversation of the loop, the work that the model handed in, and why the loop ended
    when a limit ended it."""

    handed_in: NotRequired[BaseModel | None]
    stop_reason: NotRequired[StopReason | None]


# A middleware of the loop: it reads and writes the state of the loop, with no context of a run.
type LoopMiddleware = AgentMiddleware[LoopState, None, BaseModel]


def turns_of(messages: Sequence[AnyMessage]) -> int:
    """How many times the model was asked: one message of the model for each."""
    return sum(isinstance(message, AIMessage) for message in messages)


def calls_made(messages: Sequence[AnyMessage], not_counted: Collection[str]) -> int:
    """How many calls ran and worked, without those of the tools named in `not_counted`."""
    return sum(
        isinstance(message, ToolMessage)
        and message.status == DONE_STATUS
        and message.name not in not_counted
        for message in messages
    )


def last_turn(messages: Sequence[AnyMessage]) -> tuple[AIMessage | None, list[ToolMessage]]:
    """The last message of the model and the results that answer its calls so far."""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, AIMessage):
            later = messages[index + 1 :]
            return message, [result for result in later if isinstance(result, ToolMessage)]
    return None, []
