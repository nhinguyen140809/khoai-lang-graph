"""The exports of a project, with their stored files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.exports.infrastructure.tables import ExportRow
from khoailanggraph.modules.projects import ProjectDataEraser

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.exports.application.ports import ExportFileStorage
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ExportsProjectDataEraser(ProjectDataEraser):
    """Deletes the exports of a project and their files. The files go after the rows, so that a
    failure of the deletion leaves the rows of an export with a file, not a file without rows."""

    def __init__(self, db: AsyncSession, files: ExportFileStorage) -> None:
        self._db = db
        self._files = files

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        storage_keys = (
            await self._db.scalars(
                select(ExportRow.storage_key).where(
                    ExportRow.project_id == project_id, ExportRow.storage_key.is_not(None)
                )
            )
        ).all()
        await self._db.execute(delete(ExportRow).where(ExportRow.project_id == project_id))
        for key in storage_keys:
            if key is not None:
                await self._files.delete(key)
