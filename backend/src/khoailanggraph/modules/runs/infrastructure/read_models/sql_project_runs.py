"""The runs of a project, as the artifacts ask whether a version of a document may be restored."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import exists, select

from khoailanggraph.modules.artifacts import ProjectRuns
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class SqlProjectRuns(ProjectRuns):
    """The runs of a project, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def has_queued_or_running_run(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is in the status `queued` or `running`."""
        moving = exists().where(
            RunRow.project_id == project_id,
            RunRow.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
        )
        return bool(await self._db.scalar(select(moving)))
