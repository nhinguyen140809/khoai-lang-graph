"""The lists of the threads, each thread with what its runs show."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain.thread import ThreadPage

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.threads.application.ports import (
        AccessibleProjectIds,
        ProjectAccessGuard,
        ThreadRunOverview,
    )
    from khoailanggraph.modules.threads.domain.repositories import ThreadReadRepository
    from khoailanggraph.modules.threads.domain.thread import Thread
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.kernel.run_status import RunStatus
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadSummary:
    """A thread with its run that is not finished, if any, and the status of its latest run."""

    thread: Thread
    active_run_id: UUID | None
    latest_run_status: RunStatus | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadSummaryPage:
    """One page of thread summaries, and where the next page starts; None after the last page."""

    summaries: Sequence[ThreadSummary]
    next_cursor: int | None


class ThreadSummaries:
    """Lists the threads of the projects that a user may open, each with what its runs show."""

    def __init__(
        self,
        threads: ThreadReadRepository,
        *,
        ensure_project_open: ProjectAccessGuard,
        accessible_project_ids: AccessibleProjectIds,
        runs: ThreadRunOverview,
    ) -> None:
        self._threads = threads
        self._ensure_project_open = ensure_project_open
        self._accessible_project_ids = accessible_project_ids
        self._runs = runs

    async def of_project(
        self, project_id: ProjectId, user_id: UserId, *, cursor: int, limit: int
    ) -> ThreadSummaryPage:
        """The threads of a project that the user may open, the latest message first; `not_found`
        for any other project."""
        await self._ensure_project_open(project_id, user_id)
        page = await self._threads.page_of_projects([project_id], cursor=cursor, limit=limit)
        return await self._summaries_of(page)

    async def of_user(
        self, user_id: UserId, project_id: ProjectId | None, *, cursor: int, limit: int
    ) -> ThreadSummaryPage:
        """The threads of every project that the user may open, or of one of them, the latest
        message first. A project that the user may not open has no thread here."""
        project_ids = await self._accessible_project_ids(user_id)
        if project_id is not None:
            project_ids = [given for given in project_ids if given == project_id]
        page = await self._threads.page_of_projects(project_ids, cursor=cursor, limit=limit)
        return await self._summaries_of(page)

    async def of_thread(self, thread: Thread) -> ThreadSummary:
        """One thread with what its runs show."""
        page = await self._summaries_of(ThreadPage(threads=[thread], next_cursor=None))
        return page.summaries[0]

    async def _summaries_of(self, page: ThreadPage) -> ThreadSummaryPage:
        thread_ids = [thread.id for thread in page.threads]
        active_run_ids = await self._runs.active_run_ids(thread_ids)
        latest_run_statuses = await self._runs.latest_run_statuses(thread_ids)
        return ThreadSummaryPage(
            summaries=[
                ThreadSummary(
                    thread=thread,
                    active_run_id=active_run_ids.get(thread.id),
                    latest_run_status=latest_run_statuses.get(thread.id),
                )
                for thread in page.threads
            ],
            next_cursor=page.next_cursor,
        )
