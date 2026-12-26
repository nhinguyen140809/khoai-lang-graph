"""The uploaded documents of a project, with their stored files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.documents.infrastructure.document_files import DOCUMENT_FILES_JOB
from khoailanggraph.modules.documents.infrastructure.tables import (
    DocumentVersionRow,
    UploadedDocumentRow,
)
from khoailanggraph.modules.projects import ProjectDataEraser
from khoailanggraph.shared.files.file_deletion import file_deletion_payload
from khoailanggraph.shared.jobs import enqueue

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class DocumentsProjectDataEraser(ProjectDataEraser):
    """Deletes the documents of a project and their versions, and queues the deletion of the files
    of their bytes, which a worker does once the rows are committed."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        document_ids = select(UploadedDocumentRow.id).where(
            UploadedDocumentRow.project_id == project_id
        )
        storage_keys = (
            await self._db.scalars(
                select(DocumentVersionRow.storage_key).where(
                    DocumentVersionRow.document_id.in_(document_ids)
                )
            )
        ).all()
        await self._db.execute(
            delete(DocumentVersionRow).where(DocumentVersionRow.document_id.in_(document_ids))
        )
        await self._db.execute(
            delete(UploadedDocumentRow).where(UploadedDocumentRow.project_id == project_id)
        )
        if storage_keys:
            enqueue(self._db, DOCUMENT_FILES_JOB, file_deletion_payload(storage_keys))
