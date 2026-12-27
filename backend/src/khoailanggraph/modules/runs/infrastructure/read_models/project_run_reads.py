"""How the runs of a project stand, read from the rows of `runs`, `run_steps` and `interrupts`
with the asynchronous session of a request."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import exists, select

from khoailanggraph.modules.runs.application.project_run_reads import ProjectRunReads
from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus
from khoailanggraph.modules.runs.infrastructure.repositories.repositories import (
    interrupt_of_row,
    run_of_row,
)
from khoailanggraph.modules.runs.infrastructure.repositories.run_step_rows import run_step_of_row
from khoailanggraph.modules.runs.infrastructure.tables import InterruptRow, RunRow, RunStepRow
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.step_status import StepStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.domain.interrupt import Interrupt
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId


class SqlProjectRunReads(ProjectRunReads):
    """The runs of the projects, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def latest_run(self, project_id: ProjectId, workflow_name: str) -> Run | None:
        """See the port."""
        row = await self._db.scalar(
            select(RunRow)
            .where(RunRow.project_id == project_id, RunRow.workflow_name == workflow_name)
            .order_by(RunRow.created_at.desc(), RunRow.number.desc())
            .limit(1)
        )
        return None if row is None else run_of_row(row)

    async def has_review_waiting(self, project_id: ProjectId) -> bool:
        """See the port."""
        waiting = exists().where(
            RunRow.project_id == project_id, RunRow.status == RunStatus.INTERRUPTED
        )
        return bool(await self._db.scalar(select(waiting)))

    async def last_failed_step(self, run_id: RunId) -> RunStep | None:
        """See the port."""
        row = await self._db.scalar(
            select(RunStepRow)
            .where(RunStepRow.run_id == run_id, RunStepRow.status == StepStatus.FAILED)
            .order_by(RunStepRow.sequence.desc())
            .limit(1)
        )
        return None if row is None else run_step_of_row(row)

    async def pending_review(self, run_id: RunId) -> Interrupt | None:
        """See the port."""
        row = await self._db.scalar(
            select(InterruptRow)
            .where(InterruptRow.run_id == run_id, InterruptRow.status == InterruptStatus.PENDING)
            .order_by(InterruptRow.created_at.desc())
            .limit(1)
        )
        return None if row is None else interrupt_of_row(row)


def project_run_reads(db: AsyncSession) -> ProjectRunReads:
    """The runs of the projects, read with the session of a request."""
    return SqlProjectRunReads(db)
