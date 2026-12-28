"""What the model says beside its calls, and what each call was about, reach the user as notes in
the turn that they happen."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ToolCall, UserMessage
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.agents.middleware.narration import LoopNote, LoopNoteKind
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode, read_tool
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


def test_each_subject_of_a_call_that_worked_is_a_tool_note_and_a_refused_call_has_none() -> None:
    client = FakeModelClient(
        AssistantMessage(text="", tool_calls=(_look("ab", "1"), _look("missing", "2"))),
        AssistantMessage(text="Done."),
    )
    sink = FakeNoteSink(client)

    @read_tool(Look, subjects=lambda call: [f"the word {call.word}", " "])
    def look(call: Look) -> str:
        if call.word == "missing":
            raise ToolError(ToolErrorCode.NOT_FOUND, "no such word")
        return f"about {call.word}"

    AgentLoop(client, [look], ENOUGH, WORDS, keeping=LoopKeeping(notes=sink)).run(
        [UserMessage("start")]
    )

    assert sink.notes == [LoopNote(LoopNoteKind.TOOL, "the word ab", "Look")]
    assert sink.asked_before == [1]
