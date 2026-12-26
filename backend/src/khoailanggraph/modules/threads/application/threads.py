"""Creating, changing and deleting the threads of a project."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.modules.threads.domain.thread import Thread, ThreadStatus
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
from khoailanggraph.shared.types.errors import FieldProblem, fields_invalid, invalid_state
from khoailanggraph.shared.types.field_changes import FieldChanges

if TYPE_CHECKING:
    from khoailanggraph.modules.threads.application.ports import (
        ProjectAccessGuard,
        UnfinishedThreadRuns,
    )
    from khoailanggraph.modules.threads.domain.repositories import ThreadWriteRepository
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource
    from khoailanggraph.shared.types.user_id import UserId


class ThreadField(StrEnum):
    """A field of a thread that a change may name; a problem of a change names its field so."""

    TITLE = "title"
    STATUS = "status"


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadChanges(FieldChanges[ThreadField]):
    """The fields of a thread to change; a field given as None is a problem."""

    title: str | None = None
    status: ThreadStatus | None = None


class Threads:
    """Creates, changes and deletes the threads of the projects that a user may open."""

    def __init__(
        self,
        threads: ThreadWriteRepository,
        *,
        ensure_project_open: ProjectAccessGuard,
        runs: UnfinishedThreadRuns,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._threads = threads
        self._ensure_project_open = ensure_project_open
        self._runs = runs
        self._clock = clock
        self._new_id = new_id

    async def create(self, project_id: ProjectId, user_id: UserId) -> Thread:
        """Create an empty thread of a project that the user may open; its first message later
        fills it. A project that the user may not open raises `not_found`."""
        await self._ensure_project_open(project_id, user_id)
        now = self._clock()
        thread = Thread(
            id=ThreadId(self._new_id()),
            project_id=project_id,
            created_by=user_id,
            title=None,
            status=ThreadStatus.ACTIVE,
            current_stage=None,
            last_message_at=now,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self._threads.add(thread)
        return thread

    async def update(self, thread: Thread, changes: ThreadChanges) -> Thread:
        """Change the title or the status of a thread, after checking both. A title is a text with
        more than whitespace and cannot be set back to none."""
        problems = _problems_of(changes)
        if problems:
            raise fields_invalid(problems)
        now = self._clock()
        if ThreadField.TITLE in changes.given and changes.title is not None:
            thread.rename(changes.title, now)
        if ThreadField.STATUS in changes.given:
            if changes.status is ThreadStatus.ARCHIVED:
                thread.archive(now)
            elif changes.status is ThreadStatus.ACTIVE:
                thread.restore(now)
        await self._threads.save(thread)
        return thread

    async def delete(self, thread: Thread) -> None:
        """Delete a thread. A thread with a run that is not finished is refused, so the user stops
        the run before deleting its thread. The lock of the thread is taken first, so that a
        message that starts a run of the thread meanwhile either ends before the check or waits
        until the thread is deleted."""
        await self._threads.lock(thread.id)
        if await self._runs.has_unfinished_run(thread.id):
            raise invalid_state(messages.THREAD_RUN_UNFINISHED)
        thread.delete(self._clock())
        await self._threads.save(thread)


def _problems_of(changes: ThreadChanges) -> list[FieldProblem]:
    problems: list[FieldProblem] = []
    if ThreadField.TITLE in changes.given and (changes.title is None or not changes.title.strip()):
        problems.append({"field": ThreadField.TITLE, "message": messages.TITLE_EMPTY})
    if ThreadField.STATUS in changes.given and changes.status is None:
        problems.append({"field": ThreadField.STATUS, "message": messages.STATUS_MISSING})
    return problems
