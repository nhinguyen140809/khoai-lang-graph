"""A thread of a project: the conversation in which the user writes to the agents."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime
    from uuid import UUID


class ThreadStatus(StrEnum):
    """Whether a thread is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


@dataclass(slots=True, kw_only=True)
class Thread:
    """A thread: its title, whether it is archived, and the stage that its latest run reached. A
    new thread has no title until the user gives one."""

    id: UUID
    project_id: UUID
    created_by: UUID
    title: str | None
    status: ThreadStatus
    current_stage: str | None
    last_message_at: datetime
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def is_deleted(self) -> bool:
        """Whether the thread was deleted."""
        return self.deleted_at is not None

    def rename(self, title: str, at: datetime) -> None:
        """Give the thread a title, the text without the whitespace around it."""
        self.title = title.strip()
        self.updated_at = at

    def change_status(self, status: ThreadStatus, at: datetime) -> None:
        """Archive the thread or put it back in use."""
        self.status = status
        self.updated_at = at

    def delete(self, at: datetime) -> None:
        """Delete the thread: from then on it leaves the lists and reads like a missing one."""
        self.deleted_at = at


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadPage:
    """One page of live threads, the latest message first, and where the next page starts; None
    after the last page."""

    threads: Sequence[Thread]
    next_cursor: int | None
