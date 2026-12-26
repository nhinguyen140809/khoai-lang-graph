"""The runs of a project, as the projects show them: how many are not finished, and the status
that the latest run of each conversation rolls up to."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.projects import RunOverview, UnfinishedRunCounts, UnfinishedRuns
from khoailanggraph.modules.runs.domain.run import UNFINISHED_RUN_STATUSES
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.workflow import MAIN_WORKFLOW
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId

# The status a project shows, from the one that needs the user most to the one that needs least.
ROLLUP_ORDER = (
    RunStatus.INTERRUPTED,
    RunStatus.FAILED,
    RunStatus.RUNNING,
    RunStatus.QUEUED,
    RunStatus.CANCELLED,
    RunStatus.SUCCEEDED,
)


class SqlRunOverview(RunOverview):
    """The runs of some projects in the `runs` table, as a list of projects shows them, read with
    one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def rollup_status_order(self) -> tuple[RunStatus, ...]:  # noqa: PLR6301 - implements a port
        """The statuses a project may roll up to, from the one that needs the user most."""
        return tuple(status for status in ROLLUP_ORDER)

    async def rollup_run_statuses(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, RunStatus]:
        """The status that the latest run of each conversation of each project rolls up to: the
        one that needs the user most. A run that a later run of its conversation replaced no
        longer counts; a project before its first run is missing."""
        rows = (
            await self._db.execute(
                select(RunRow.project_id, RunRow.thread_id, RunRow.number, RunRow.status).where(
                    RunRow.project_id.in_(project_ids),
                    RunRow.workflow_name == MAIN_WORKFLOW.name,
                )
            )
        ).all()
        latest: dict[ThreadId, tuple[ProjectId, int, str]] = {}
        for row_project_id, thread_id, number, row_status in rows:
            if thread_id not in latest or number > latest[thread_id][1]:
                latest[thread_id] = (row_project_id, number, str(row_status))
        statuses: dict[ProjectId, set[str]] = defaultdict(set)
        for project_id, _number, status in latest.values():
            statuses[project_id].add(status)
        return {
            project_id: next(status for status in ROLLUP_ORDER if status in found)
            for project_id, found in statuses.items()
        }

    async def unfinished_run_counts(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, UnfinishedRunCounts]:
        """How many runs of each project are not finished, by status; a project whose runs are
        all finished is missing."""
        statement = (
            select(RunRow.project_id, RunRow.status, func.count())
            .where(RunRow.project_id.in_(project_ids), RunRow.status.in_(UNFINISHED_RUN_STATUSES))
            .group_by(RunRow.project_id, RunRow.status)
        )
        counts: dict[ProjectId, dict[str, int]] = defaultdict(dict)
        for project_id, status, count in (await self._db.execute(statement)).all():
            counts[project_id][status] = int(count)
        return {
            project_id: UnfinishedRunCounts(
                queued=by_status.get(RunStatus.QUEUED, 0),
                running=by_status.get(RunStatus.RUNNING, 0),
                interrupted=by_status.get(RunStatus.INTERRUPTED, 0),
            )
            for project_id, by_status in counts.items()
        }


class SqlUnfinishedRuns(UnfinishedRuns):
    """The runs of a project in the `runs` table that are not finished, read with one database
    session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def has_unfinished_run(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is queued, running or waiting for a review."""
        count = await self._db.scalar(
            select(func.count()).where(
                RunRow.project_id == project_id, RunRow.status.in_(UNFINISHED_RUN_STATUSES)
            )
        )
        return bool(count)
