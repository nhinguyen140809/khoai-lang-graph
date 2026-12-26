"""The uploaded documents of a project, with their stored files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.documents.infrastructure.tables import (
    DocumentVersionRow,
    UploadedDocumentRow,
)
from khoailanggraph.modules.projects import ProjectDataEraser

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.documents.application.ports import DocumentFileStorage
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class DocumentsProjectDataEraser(ProjectDataEraser):
    """Deletes the documents of a project, their versions and the files of their bytes. The files
    go after the rows, so that a failure of the deletion leaves the rows of a document with a
    file, not a file without rows."""

    def __init__(self, db: AsyncSession, files: DocumentFileStorage) -> None:
        self._db = db
        self._files = files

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
        for key in storage_keys:
            await self._files.delete(key)
