"""A thread of a project: the conversation in which the user writes to the agents."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.shared.types.errors import not_found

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
    new thread has no title until the user gives one.

    Its lifecycle: an archived thread is put aside but keeps taking a new title; a deleted one
    takes nothing and reads like a missing one. A change to the status that the thread has
    already changes nothing."""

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

    def rename(self, title: str, now: datetime) -> None:
        """Give the thread a title, the text without the whitespace around it; the title it has
        changes nothing."""
        self._check_not_deleted()
        if title.strip() == self.title:
            return
        self.title = title.strip()
        self.updated_at = now

    def archive(self, now: datetime) -> None:
        """Put the thread aside; it keeps its title and takes a new one."""
        self._check_not_deleted()
        if self.status is not ThreadStatus.ARCHIVED:
            self.status = ThreadStatus.ARCHIVED
            self.updated_at = now

    def restore(self, now: datetime) -> None:
        """Put an archived thread back in use."""
        self._check_not_deleted()
        if self.status is not ThreadStatus.ACTIVE:
            self.status = ThreadStatus.ACTIVE
            self.updated_at = now

    def delete(self, now: datetime) -> None:
        """Delete the thread: from then on it leaves the lists and reads like a missing one."""
        self._check_not_deleted()
        self.deleted_at = now

    def _check_not_deleted(self) -> None:
        if self.is_deleted():
            raise not_found(messages.THREAD_NOT_FOUND)


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadPage:
    """One page of live threads, the latest message first, and where the next page starts; None
    after the last page."""

    threads: Sequence[Thread]
    next_cursor: int | None
