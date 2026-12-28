"""What the model says beside its calls reaches the user as a note in the turn that it says it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ToolCall, UserMessage
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.agents.middleware.narration import LoopNote, LoopNoteKind
from khoailanggraph.shared.agents.tools import read_tool
from support.fake_model_client import FakeModelClient

if TYPE_CHECKING:
    from collections.abc import Sequence

WORDS = LoopWords(
    refused=lambda issues: f"refused {issues[0].path}",
    unknown_tool=lambda names: f"use {'/'.join(names)}",
    no_calls_left="no calls left",
)
ENOUGH = LoopLimits(max_turns=5, max_tool_calls=5)


class Look(BaseModel):
    """Look something up."""

    word: str


class FakeNoteSink:
    """The notes of a loop in the order that they were given, with what the model had been told
    when each came."""

    def __init__(self, client: FakeModelClient) -> None:
        self.notes: list[LoopNote] = []
        self.asked_before: list[int] = []
        self._client = client

    def __call__(self, notes: Sequence[LoopNote]) -> None:
        self.notes.extend(notes)
        self.asked_before.append(len(self._client.read))


def _look(word: str, call_id: str) -> ToolCall:
    return ToolCall(call_id, "Look", {"word": word})


def test_the_text_beside_the_calls_of_a_turn_is_a_doing_note_sent_before_the_next_turn() -> None:
    client = FakeModelClient(
        AssistantMessage(text=" I look up the word first. ", tool_calls=(_look("ab", "1"),)),
        AssistantMessage(text="", tool_calls=(_look("cd", "2"),)),
        AssistantMessage(text="Done."),
    )
    sink = FakeNoteSink(client)
    tools = [read_tool(Look)(lambda call: f"about {call.word}")]

    AgentLoop(client, tools, ENOUGH, WORDS, keeping=LoopKeeping(notes=sink)).run(
        [UserMessage("start")]
    )

    assert sink.notes == [LoopNote(LoopNoteKind.DOING, "I look up the word first.")]
    assert sink.asked_before == [1]
