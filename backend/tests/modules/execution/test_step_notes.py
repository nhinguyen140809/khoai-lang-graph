"""Which notes of a step are kept, and what they carry."""

from __future__ import annotations

from khoailanggraph.modules.execution.infrastructure.recording.journal import step_note_fields
from khoailanggraph.modules.workflow import latest_definition

VERSION = latest_definition().version


def test_a_note_of_a_tool_keeps_the_name_of_the_tool() -> None:
    note = {"kind": "tool", "tool": "web_search", "text": "Looking at what students say."}

    assert step_note_fields(note, VERSION) == note


def test_a_note_of_another_kind_carries_no_tool() -> None:
    kept = step_note_fields({"kind": "finding", "tool": "web_search", "text": "A gap."}, VERSION)

    assert kept == {"kind": "finding", "text": "A gap."}


def test_a_note_of_a_tool_the_definition_does_not_list_is_left_out() -> None:
    assert (
        step_note_fields({"kind": "tool", "tool": "teleport", "text": "Jumping."}, VERSION) is None
    )
    assert step_note_fields({"kind": "tool", "text": "No tool named."}, VERSION) is None


def test_an_empty_note_or_one_of_an_unknown_kind_is_left_out() -> None:
    assert step_note_fields({"kind": "doing", "text": "  "}, VERSION) is None
    assert step_note_fields({"kind": "mood", "text": "Happy."}, VERSION) is None


def test_a_long_note_is_shortened() -> None:
    kept = step_note_fields({"kind": "doing", "text": "word " * 100}, VERSION)

    assert kept is not None
    assert len(kept["text"]) <= 160
