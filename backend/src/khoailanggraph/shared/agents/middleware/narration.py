"""What the model says while it works reaches the user in the turn that it says it.

The model often writes a short sentence beside the calls of a turn: what it is about to do, and
why. Without this middleware the sentence stays in the conversation, and the user learns of the
work only when the loop has ended. Here each such sentence becomes a note of kind `doing`, given
to the sink of the loop as soon as the model has answered.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.loop_state import LoopState

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from langgraph.runtime import Runtime


class LoopNoteKind(StrEnum):
    """What a note of a loop tells the user."""

    # What the model is doing, did or is about to do, in its own words.
    DOING = "doing"


@dataclass(frozen=True, slots=True)
class LoopNote:
    """A note of a loop to the user, in the words of the model."""

    kind: LoopNoteKind
    text: str

    def as_json(self) -> dict[str, str]:
        """The note as a JSON object."""
        return {"kind": self.kind, "text": self.text}


# Where the notes of a loop go as soon as they are made, such as the notes of a step.
type NoteSink = Callable[[Sequence[LoopNote]], None]


class Narration(AgentMiddleware[LoopState, None, BaseModel]):
    """Gives `sink` the text that the model writes beside its calls, as a `doing` note."""

    state_schema = LoopState

    def __init__(self, sink: NoteSink) -> None:
        super().__init__()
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
