"""The trace links of a project."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete

from khoailanggraph.modules.projects import ProjectDataEraser
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class TraceLinksProjectDataEraser(ProjectDataEraser):
    """Deletes the trace links of a project."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        await self._db.execute(delete(TraceLinkRow).where(TraceLinkRow.project_id == project_id))
