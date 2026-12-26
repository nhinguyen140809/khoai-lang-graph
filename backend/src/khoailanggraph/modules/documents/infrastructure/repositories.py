"""The repositories of the documents over their tables, in the transaction of the caller: one for
callers that await and one for a run that does not."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import and_, case, func, select, update

from khoailanggraph.modules.documents.domain.document import (
    DocumentPage,
    DocumentText,
    DocumentVersion,
    TextStatus,
    UploadedDocument,
    VersionContent,
)
from khoailanggraph.modules.documents.domain.repositories import (
    DocumentReadRepository,
    DocumentTextRepository,
    DocumentWriteRepository,
    QueuedTextRepository,
)
from khoailanggraph.modules.documents.infrastructure.tables import (
    DocumentVersionRow,
    UploadedDocumentRow,
)
from khoailanggraph.shared.database.numbering import insert_numbered
from khoailanggraph.shared.database.paging import fetch_page
from khoailanggraph.shared.time.utc import assume_utc, assume_utc_or_none

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

# What the error of a version that got no number calls it.
_NUMBERED_ROW = "document version"


def _document_of(row: UploadedDocumentRow) -> UploadedDocument:
    return UploadedDocument(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        filename=row.filename,
        format=row.format,
        latest_version=row.latest_version,
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
        deleted_at=assume_utc_or_none(row.deleted_at),
    )


def _write_document(row: UploadedDocumentRow, document: UploadedDocument) -> None:
    row.project_id = document.project_id
    row.title = document.title
    row.filename = document.filename
    row.format = document.format
    row.created_at = document.created_at
    row.updated_at = document.updated_at
    row.deleted_at = document.deleted_at


def _version_of(row: DocumentVersionRow) -> DocumentVersion:
    return DocumentVersion(
        id=row.id,
        document_id=row.document_id,
        version=row.version,
        content=VersionContent(
            size_bytes=row.size_bytes,
            text=row.text_extract,
            storage_key=row.storage_key,
            text_status=row.text_status,
        ),
        created_at=assume_utc(row.created_at),
    )


def _version_row(version: DocumentVersion) -> DocumentVersionRow:
    return DocumentVersionRow(
        id=version.id,
        document_id=version.document_id,
        version=version.version,
        size_bytes=version.content.size_bytes,
        text_extract=version.content.text,
        storage_key=version.content.storage_key,
        text_status=version.content.text_status,
        created_at=version.created_at,
    )


class SqlDocumentRepository(DocumentReadRepository, DocumentWriteRepository):
    """The documents in the `source_documents` table and their versions in `document_versions`,
    as they are read (`DocumentReadRepository`) and as they are added and changed
    (`DocumentWriteRepository`)."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        """The document with this id, deleted or not; None when there is none."""
        row = await self._db.get(UploadedDocumentRow, document_id)
        return None if row is None else _document_of(row)

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> DocumentPage:
        """The live documents of a project, newest first, from the position `cursor`."""
        statement = (
            select(UploadedDocumentRow)
            .where(
                UploadedDocumentRow.project_id == project_id,
                UploadedDocumentRow.deleted_at.is_(None),
            )
            .order_by(UploadedDocumentRow.created_at.desc(), UploadedDocumentRow.id)
        )
        rows, next_cursor = await fetch_page(self._db, statement, cursor=cursor, limit=limit)
        return DocumentPage(documents=[_document_of(row) for row in rows], next_cursor=next_cursor)

    async def versions_of(self, document_id: UUID) -> Sequence[DocumentVersion]:
        """The versions of a document, oldest first."""
        rows = await self._db.scalars(
            select(DocumentVersionRow)
            .where(DocumentVersionRow.document_id == document_id)
            .order_by(DocumentVersionRow.version)
        )
        return [_version_of(row) for row in rows]

    async def add(self, document: UploadedDocument) -> None:
        """Keep a new document."""
        row = UploadedDocumentRow(id=document.id, latest_version=document.latest_version)
        _write_document(row, document)
        self._db.add(row)
        await self._db.flush()

    async def save(self, document: UploadedDocument) -> None:
        """Keep the changes of a document. Its latest version number changes only with a new
        version."""
        row = await self._db.get_one(UploadedDocumentRow, document.id)
        _write_document(row, document)
        await self._db.flush()

    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        """Keep the version that `build` makes for the number after the last stored one, and make
        it the latest version of the document unless a higher one is already there. The database
        refuses a number that another upload took meanwhile, and the version is written again
        with the next one; it also compares the stored latest version, so an upload that ends
        later with a lower number never takes the latest version back."""
        last_version = select(func.max(DocumentVersionRow.version)).where(
            DocumentVersionRow.document_id == document_id
        )
        row = await self._db.run_sync(
            lambda session: insert_numbered(
                session,
                last_version,
                lambda number: _version_row(build(number)),
                what=_NUMBERED_ROW,
            )
        )
        latest = UploadedDocumentRow.latest_version
        await self._db.execute(
            update(UploadedDocumentRow)
            .where(UploadedDocumentRow.id == document_id)
            .values(latest_version=case((latest < row.version, row.version), else_=latest))
        )
        # The update bypasses the row that the session holds, so the row is read again: a later
        # read of the document in this transaction sees the new latest version.
        document_row = await self._db.get_one(UploadedDocumentRow, document_id)
        await self._db.refresh(document_row, ["latest_version"])
        return _version_of(row)


class SyncSqlDocumentRepository(QueuedTextRepository, DocumentTextRepository):
    """The documents in their tables, for a caller that does not await: the versions whose text is
    read after the upload (`QueuedTextRepository`) and the texts of a project
    (`DocumentTextRepository`)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def by_id(self, document_id: UUID) -> UploadedDocument | None:  # noqa: D102 - see QueuedTextRepository
        row = self._db.get(UploadedDocumentRow, document_id)
        return None if row is None else _document_of(row)

    def version_by_id(self, version_id: UUID) -> DocumentVersion | None:  # noqa: D102 - see QueuedTextRepository
        row = self._db.get(DocumentVersionRow, version_id)
        return None if row is None else _version_of(row)

    def save_version(self, version: DocumentVersion) -> None:  # noqa: D102 - see QueuedTextRepository
        self._db.execute(
            update(DocumentVersionRow)
            .where(DocumentVersionRow.id == version.id)
            .values(text_extract=version.content.text, text_status=version.content.text_status)
        )

    def latest_texts_of_project(self, project_id: ProjectId) -> Sequence[DocumentText]:
        """The latest text of each live document of a project whose text has been read, newest
        document first, in one query."""
        rows = self._db.execute(
            select(
                UploadedDocumentRow.title,
                UploadedDocumentRow.filename,
                DocumentVersionRow.text_extract,
            )
            .join(
                DocumentVersionRow,
                and_(
                    DocumentVersionRow.document_id == UploadedDocumentRow.id,
                    DocumentVersionRow.version == UploadedDocumentRow.latest_version,
                ),
            )
            .where(
                UploadedDocumentRow.project_id == project_id,
                UploadedDocumentRow.deleted_at.is_(None),
                DocumentVersionRow.text_status == TextStatus.READY,
            )
            .order_by(UploadedDocumentRow.created_at.desc())
        )
        return [
            DocumentText(title=title, filename=filename, text=text)
            for title, filename, text in rows
        ]
