"""A partial change: only the fields that a request names take a new value."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from khoailanggraph.shared.entities.field_changes import FieldChanges


class _NoteField(StrEnum):
    TEXT = "text"
    PINNED = "pinned"


@dataclass(frozen=True, slots=True, kw_only=True)
class _NoteChanges(FieldChanges[_NoteField]):
    text: str | None = None
    pinned: bool | None = None


def test_the_values_of_a_change_are_those_of_the_given_fields_only() -> None:
    changes = _NoteChanges(given=frozenset({_NoteField.PINNED}), text="ignored", pinned=None)

    assert changes.values() == {_NoteField.PINNED: None}
