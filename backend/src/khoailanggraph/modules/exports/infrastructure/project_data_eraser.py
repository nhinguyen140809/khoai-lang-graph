"""The exports of a project, with their stored files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.exports.infrastructure.export_files import EXPORT_FILES_JOB
from khoailanggraph.modules.exports.infrastructure.tables import ExportRow
from khoailanggraph.modules.projects import ProjectDataEraser
from khoailanggraph.shared.files.file_deletion import file_deletion_payload
from khoailanggraph.shared.jobs import enqueue

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ExportsProjectDataEraser(ProjectDataEraser):
    """Deletes the exports of a project, and queues the deletion of their files, which a worker
    does once the rows are committed."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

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
        keys = [key for key in storage_keys if key]
        if keys:
            enqueue(self._db, EXPORT_FILES_JOB, file_deletion_payload(keys))
