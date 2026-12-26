"""The runs of a thread, as the threads show them: the run that is not finished, and the status of
the latest run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.runs.domain.run import UNFINISHED_RUN_STATUSES
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.threads import ThreadRunOverview, UnfinishedThreadRuns
from khoailanggraph.modules.workflow import MAIN_WORKFLOW

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId
    from khoailanggraph.shared.kernel.run_status import RunStatus


class SqlThreadRunOverview(ThreadRunOverview):
    """The runs of the main workflow of some threads in the `runs` table, as a list of threads
    shows them, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def active_run_ids(self, thread_ids: Collection[ThreadId]) -> dict[ThreadId, RunId]:
        """The run of each thread that is queued, running or waiting for a review; a thread holds
        at most one such run of each workflow. A thread without one is missing."""
        rows = await self._db.execute(
            select(RunRow.thread_id, RunRow.id).where(
                RunRow.thread_id.in_(thread_ids),
                RunRow.workflow_name == MAIN_WORKFLOW.name,
                RunRow.status.in_(UNFINISHED_RUN_STATUSES),
            )
        )
        return {row.thread_id: row.id for row in rows}

    async def latest_run_statuses(
        self, thread_ids: Collection[ThreadId]
    ) -> dict[ThreadId, RunStatus]:
        """The status of the latest run of each thread, finished or not; a thread before its first
        run is missing."""
        rows = await self._db.execute(
            select(RunRow.thread_id, RunRow.number, RunRow.status).where(
                RunRow.thread_id.in_(thread_ids),
                RunRow.workflow_name == MAIN_WORKFLOW.name,
            )
        )
        latest: dict[ThreadId, tuple[int, RunStatus]] = {}
        for thread_id, number, status in rows.all():
            if thread_id not in latest or number > latest[thread_id][0]:
                latest[thread_id] = (number, status)
        return {thread_id: status for thread_id, (_, status) in latest.items()}


class SqlUnfinishedThreadRuns(UnfinishedThreadRuns):
    """The runs of a thread in the `runs` table that are not finished, read with one database
    session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def has_unfinished_run(self, thread_id: ThreadId) -> bool:
        """Whether a run of the thread, of any workflow, is queued, running or waiting for a
        review."""
        count = await self._db.scalar(
            select(func.count()).where(
                RunRow.thread_id == thread_id, RunRow.status.in_(UNFINISHED_RUN_STATUSES)
            )
        )
        return bool(count)
