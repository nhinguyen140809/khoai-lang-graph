"""The ways in which the model of an agent role reaches the result of a step.

The node of a role builds the messages of its prompt and reads the work that the agent hands in;
how the agent gets there is the strategy that the workflow definition names for the role.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.ports import RunLimitError
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.agents.middleware.loop_context import LoopContext
    from khoailanggraph.shared.agents.middleware.narration import NoteSink
    from khoailanggraph.shared.agents.middleware.replay import CallStore
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.agents.tools import AgentTool


class StepAgent[T: BaseModel](Protocol):
    """The model of a role working through one step, from the messages of its prompt to the work it
    hands in."""

    def hand_in(self, messages: Sequence[ChatMessage]) -> T:
        """The work of the step, checked against its schema."""
        ...


class StructuredOutputAgent[T: BaseModel](StepAgent[T]):
    """An agent that answers once: its structured output is the work it hands in."""

    def __init__(
        self, client: ModelClient, schema: type[T], closed_fields: Sequence[ClosedField]
    ) -> None:
        self._client = client
        self._schema = schema
        self._closed_fields = closed_fields

    def hand_in(self, messages: Sequence[ChatMessage]) -> T:
        """The checked answer of the model as the schema of the step."""
        return self._client.structured(messages, self._schema, self._closed_fields)


@dataclass(frozen=True)
class ToolLoopSettings:
    """What the loop of a role is built from besides its model: the tools in the order the model
    reads them, the limits, the words of the loop, what keeps its conversation within its size
    (None to keep all of it), the store in which a rerun of the step finds the calls that the
    loop made before (None to call again), and where what the model says while it works goes
    (None to leave it in the conversation)."""

    tools: Sequence[AgentTool]
    limits: LoopLimits
    words: LoopWords
    context: LoopContext | None = None
    calls: CallStore | None = None
    notes: NoteSink | None = None


class ToolLoopAgent[T: BaseModel](StepAgent[T]):
    """An agent that calls the tools of its role over several turns, which read and write the
    entries of the step, and hands in its work with the tool that ends the loop."""

    def __init__(
        self, client: ModelClient, settings: ToolLoopSettings, submission: type[T]
    ) -> None:
        self._client = client
        self._settings = settings
        self._submission = submission

    def hand_in(self, messages: Sequence[ChatMessage]) -> T:
        """The work that the model handed in. Raises `RunLimitError` with `output_invalid` when
        the loop ended without it."""
        settings = self._settings
        keeping = LoopKeeping(settings.context, settings.calls, settings.notes)
        loop = AgentLoop(
            self._client, settings.tools, settings.limits, settings.words, keeping=keeping
        )
        outcome = loop.run(list(messages))
        if isinstance(outcome.handed_in, self._submission):
            return outcome.handed_in
        msg = (
            f"the agent handed in no work: its loop ended by {outcome.reason} after "
            f"{outcome.turns} turns and {outcome.tool_calls} tool calls"
        )
        raise RunLimitError(ErrorCode.OUTPUT_INVALID, msg)
