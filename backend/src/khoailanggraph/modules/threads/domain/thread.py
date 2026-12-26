"""A thread of a project: the conversation in which the user writes to the agents."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, NewType

from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.shared.entities.soft_deletion import SoftDeletable

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId


class ThreadStatus(StrEnum):
    """Whether a thread is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


# The stage that the latest run of a thread reached, by the key that the workflow gives it. The
# thread keeps and shows it, and never reads what it means.
ThreadStage = NewType("ThreadStage", str)


@dataclass(slots=True, kw_only=True)
class Thread(SoftDeletable):
    """A thread: its title, whether it is archived, and the stage that its latest run reached. A
    new thread has no title until the user gives one.

    Its lifecycle: an archived thread is put aside but keeps taking a new title; a deleted one
    takes nothing and reads like a missing one. A change to the status that the thread has
    already changes nothing."""

    id: ThreadId
    project_id: ProjectId
    created_by: UUID
    title: str | None
    status: ThreadStatus
    current_stage: ThreadStage | None
    last_message_at: datetime
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def rename(self, title: str, now: datetime) -> None:
        """Give the thread a title, the text without the whitespace around it; the title it has
        changes nothing."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        if title.strip() == self.title:
            return
        self.title = title.strip()
        self.updated_at = now

    def archive(self, now: datetime) -> None:
        """Put the thread aside; it keeps its title and takes a new one."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        if self.status is not ThreadStatus.ARCHIVED:
            self.status = ThreadStatus.ARCHIVED
            self.updated_at = now

    def restore(self, now: datetime) -> None:
        """Put an archived thread back in use."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        if self.status is not ThreadStatus.ACTIVE:
            self.status = ThreadStatus.ACTIVE
            self.updated_at = now

    def delete(self, now: datetime) -> None:
        """Delete the thread: from then on it leaves the lists and reads like a missing one."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        self.deleted_at = now

    def note_message(self, now: datetime) -> None:
        """A message was added at `now`, which is then the time of the latest message. The thread
        itself does not change, so the time of its last change stays."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        self.last_message_at = now

    def move_to_stage(self, stage: ThreadStage) -> None:
        """The latest run of the thread reached the stage; the thread itself does not change."""
        self.check_not_deleted(messages.THREAD_NOT_FOUND)
        self.current_stage = stage


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadPage:
    """One page of live threads, the latest message first, and where the next page starts; None
    after the last page."""

    threads: Sequence[Thread]
    next_cursor: int | None
