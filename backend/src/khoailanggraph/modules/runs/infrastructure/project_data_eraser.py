"""The runs of a project, with their steps, events, reviews and directives, and the summaries of
its long conversations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.projects import ProjectDataEraser
from khoailanggraph.modules.runs.infrastructure.tables import (
    DirectiveRow,
    HumanDecisionRow,
    InterruptRow,
    MemorySummaryRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class RunsProjectDataEraser(ProjectDataEraser):
    """Deletes the runs of a project and everything that hangs on them."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        run_ids = select(RunRow.id).where(RunRow.project_id == project_id)
        # The decisions refer to the interrupts, so they go first.
        for table in (HumanDecisionRow, InterruptRow, DirectiveRow, RunEventRow, RunStepRow):
            await self._db.execute(delete(table).where(table.run_id.in_(run_ids)))
        await self._db.execute(delete(RunRow).where(RunRow.project_id == project_id))
        await self._db.execute(
            delete(MemorySummaryRow).where(MemorySummaryRow.project_id == project_id)
        )
