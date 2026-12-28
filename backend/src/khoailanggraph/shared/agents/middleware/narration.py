"""What the model says and does while it works reaches the user in the turn that it happens.

The model often writes a short sentence beside the calls of a turn: what it is about to do, and
why. Without this middleware the sentence stays in the conversation, and the user learns of the
work only when the loop has ended. Here each such sentence becomes a note of kind `doing`, given
to the sink of the loop as soon as the model has answered, and each call that worked becomes a
note of kind `tool` for each of its subjects, such as the title of the document that it read.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.library_messages import DONE_STATUS
from khoailanggraph.shared.agents.loop_state import LoopState

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from langchain.agents.middleware import ToolCallRequest
    from langgraph.runtime import Runtime
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool


class LoopNoteKind(StrEnum):
    """What a note of an agent tells the user: one set for the notes of the loop and those that
    the agent writes in its answer."""

    # What the model is doing, did or is about to do, in its own words.
    DOING = "doing"
    # Something that the user may care about, such as a gap or a problem met on the way.
    FINDING = "finding"
    # What one call of a tool was about.
    TOOL = "tool"


@dataclass(frozen=True, slots=True)
class LoopNote:
    """A note of a loop to the user: the words of the model, or the subject of a call of the
    tool that `tool` names."""

    kind: LoopNoteKind
    text: str
    tool: str | None = None

    def as_json(self) -> dict[str, str]:
        """The note as a JSON object."""
        tool = {} if self.tool is None else {"tool": self.tool}
        return {"kind": self.kind, "text": self.text, **tool}


# Where the notes of a loop go as soon as they are made, such as the notes of a step.
type NoteSink = Callable[[Sequence[LoopNote]], None]


class Narration(AgentMiddleware[LoopState, None, BaseModel]):
    """Gives `sink` the text that the model writes beside its calls, as a `doing` note, and the
    subjects of each call that worked, as `tool` notes."""

    state_schema = LoopState

    def __init__(self, tools: Mapping[str, AgentTool], sink: NoteSink) -> None:
        super().__init__()
        self._tools = tools
        self._sink = sink

    @override
    def after_model(self, state: LoopState, runtime: Runtime[None]) -> dict[str, object] | None:
        """Send the text of a turn that calls tools. A turn without calls is the last answer of
        the model, which the caller reads, so it is not a note."""
        del runtime
        model_message = state["messages"][-1]
        if not isinstance(model_message, AIMessage) or not model_message.tool_calls:
            return None
        text = model_message.text.strip()
        if text:
            self._sink([LoopNote(LoopNoteKind.DOING, text)])
        return None

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run the call, then send a note for each subject of it when it worked."""
        result = handler(tool_request)
        name = tool_request.tool_call["name"]
        tool = self._tools.get(name)
        if tool is None or not isinstance(result, ToolMessage) or result.status != DONE_STATUS:
            return result
        call = result.artifact
        if not isinstance(call, BaseModel):
            return result
        notes = [
            LoopNote(LoopNoteKind.TOOL, subject, name)
            for subject in tool.subjects(call)
            if subject.strip()
        ]
        if notes:
            self._sink(notes)
        return result
