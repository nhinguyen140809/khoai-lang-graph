"""Soft deletion: a deleted entity reads like a missing one."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from khoailanggraph.shared.entities.soft_deletion import SoftDeletable
from khoailanggraph.shared.types.errors import AppError, ErrorCode

NOW = datetime(2026, 12, 23, tzinfo=UTC)
GONE = "The note does not exist."


@dataclass(slots=True, kw_only=True)
class _Note(SoftDeletable):
    text: str
    deleted_at: datetime | None = None


def test_a_note_without_a_deletion_time_is_not_deleted() -> None:
    note = _Note(text="Plan")

    note.check_not_deleted(GONE)

    assert not note.is_deleted()


def test_a_deleted_note_reads_like_a_missing_one() -> None:
    note = _Note(text="Plan", deleted_at=NOW)

    with pytest.raises(AppError) as raised:
        note.check_not_deleted(GONE)

    assert note.is_deleted()
    assert (raised.value.code, raised.value.detail) == (ErrorCode.NOT_FOUND, GONE)
