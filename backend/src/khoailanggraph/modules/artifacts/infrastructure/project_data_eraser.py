"""The artifacts of a project, with their items and revisions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
    ProjectKeyCounterRow,
)
from khoailanggraph.modules.projects import ProjectDataEraser

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ArtifactsProjectDataEraser(ProjectDataEraser):
    """Deletes the artifacts of a project, their items, their revisions and the key counter."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        item_ids = select(ArtifactItemRow.id).where(ArtifactItemRow.project_id == project_id)
        artifact_ids = select(ArtifactRow.id).where(ArtifactRow.project_id == project_id)
        await self._db.execute(delete(ItemRevisionRow).where(ItemRevisionRow.item_id.in_(item_ids)))
        await self._db.execute(
            delete(ArtifactRevisionRow).where(ArtifactRevisionRow.artifact_id.in_(artifact_ids))
        )
        await self._db.execute(
            delete(ArtifactItemRow).where(ArtifactItemRow.project_id == project_id)
        )
        await self._db.execute(delete(ArtifactRow).where(ArtifactRow.project_id == project_id))
        await self._db.execute(
            delete(ProjectKeyCounterRow).where(ProjectKeyCounterRow.project_id == project_id)
        )
