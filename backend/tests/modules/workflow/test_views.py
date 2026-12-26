"""The lines that agents read: each names the item it shows by the key the item is stored under."""

from __future__ import annotations

from typing import Any, cast

from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    transcript_lines,
)
from khoailanggraph.shared.ids.numbered_keys import nested_key

PERSONA = "PER-001"


def _message(position: int, speaker: str) -> Any:
    return cast(
        "Any",
        {
            "key": nested_key(PERSONA, position),
            "content": {"speaker": speaker, "content": f"words of message {position}"},
        },
    )


def _interview(count: int) -> list[Any]:
    return [_message(n, "INT" if n % 2 else PERSONA) for n in range(1, count + 1)]


def test_a_long_transcript_keeps_the_order_and_the_key_of_each_message() -> None:
    lines = transcript_lines(PERSONA, _interview(12))

    assert lines[1] == "PER-001#2 persona: words of message 2"
    assert lines[9] == "PER-001#10 persona: words of message 10"
    assert [line.split(" ", 1)[0] for line in lines] == [f"PER-001#{n}" for n in range(1, 13)]


def test_the_tail_of_a_transcript_names_its_messages_by_their_own_keys() -> None:
    tail = _interview(12)[-4:]

    lines = transcript_lines(PERSONA, tail)

    assert lines[0] == "PER-001#9 interviewer: words of message 9"
    assert lines[-1] == "PER-001#12 persona: words of message 12"
