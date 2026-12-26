"""Soft deletion: a deleted entity keeps its row with the time of its deletion, and reads like a
missing one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from datetime import datetime


class SoftDeletable:
    """An entity that a deletion hides instead of removing. The entity declares `deleted_at`
    itself, as one of its fields."""

    __slots__ = ()

    deleted_at: datetime | None

    def is_deleted(self) -> bool:
        """Whether the entity has been deleted."""
        return self.deleted_at is not None

    def check_not_deleted(self, not_found_message: str) -> None:
        """Raise `not_found` with the message when the entity has been deleted, so that a change of
        a deleted entity answers as a change of a missing one does."""
        if self.is_deleted():
            raise not_found(not_found_message)
