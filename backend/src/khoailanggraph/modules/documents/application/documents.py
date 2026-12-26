"""Uploading and deleting the documents of a project."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.modules.documents.domain.document import (
    UNNAMED_FILE,
    DocumentFormat,
    DocumentVersion,
    UploadedDocument,
    VersionContent,
    given_title,
)
from khoailanggraph.shared.types.errors import AppError, ErrorCode, not_found

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import DocumentFileStorage
    from khoailanggraph.modules.documents.application.text_reading import TextReading
    from khoailanggraph.modules.documents.domain.repositories import DocumentWriteRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource

# The version number that a new document has before its first version is kept.
_NO_VERSION = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class Upload:
    """One uploaded file: its name (None when it came without one) and bytes, the title that the
    user gave, and the document it is a new version of (None for a new document)."""

    filename: str | None
    payload: bytes
    title: str | None
    document_id: UUID | None

    @property
    def kept_filename(self) -> str:
        """The name that the document keeps: the name of the file, or `UNNAMED_FILE` for a file
        that came without one."""
        return self.filename or UNNAMED_FILE


class Documents:
    """Adds the uploads of a project as documents or as their new versions, and deletes
    documents. A version is never changed once it is kept."""

    def __init__(
        self,
        repository: DocumentWriteRepository,
        *,
        files: DocumentFileStorage,
        texts: TextReading,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._repository = repository
        self._files = files
        self._texts = texts
        self._clock = clock
        self._new_id = new_id

    async def upload(self, project_id: ProjectId, upload: Upload) -> DocumentVersion:
        """Keep the file as the first version of a new document, or as the next version of the
        document that the upload names. The text of the file is cut at the most characters that
        a document keeps. The bytes are dropped again when the version cannot be kept."""
        document_format = self._texts.format_of(upload.kept_filename)
        self._texts.ensure_recognized(document_format, upload.payload)
        now = self._clock()
        document = await self._document_of_upload(project_id, upload, document_format, now)
        content = await self._content_of(document_format, upload.payload)
        try:
            version = await self._repository.add_next_version(
                document.id,
                lambda number: DocumentVersion(
                    id=self._new_id(),
                    document_id=document.id,
                    version=number,
                    content=content,
                    created_at=now,
                ),
            )
            await self._texts.queue(version)
        except BaseException:
            await self._files.delete(content.storage_key)
            raise
        return version

    async def delete(self, document: UploadedDocument) -> None:
        """Leave the document out of the lists; its versions stay stored."""
        await self._repository.save(document.deleted(self._clock()))

    async def _document_of_upload(
        self, project_id: ProjectId, upload: Upload, document_format: DocumentFormat, now: datetime
    ) -> UploadedDocument:
        """The new document of the upload, or the document that it is a new version of; `not_found`
        when that one is not a live document of the project, and `unsupported_format` when
        the upload is not of its format."""
        if upload.document_id is None:
            document = UploadedDocument(
                id=self._new_id(),
                project_id=project_id,
                title=given_title(upload.title) or upload.kept_filename,
                filename=upload.kept_filename,
                format=document_format,
                latest_version=_NO_VERSION,
                created_at=now,
                updated_at=now,
            )
            await self._repository.add(document)
            return document
        found = await self._repository.by_id(upload.document_id)
        if found is None or not found.is_live_in(project_id):
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        if not found.accepts_version_of(document_format):
            message = messages.VERSION_FORMAT_DIFFERS.format(format=found.format)
            raise AppError(ErrorCode.UNSUPPORTED_FORMAT, message)
        document = found.after_new_version(upload.title, now)
        await self._repository.save(document)
        return document

    async def _content_of(self, document_format: DocumentFormat, payload: bytes) -> VersionContent:
        """The bytes kept in the file storage, with their text when it is read now."""
        text, status = await self._texts.text_at_upload(document_format, payload)
        storage_key = await self._files.save(payload)
        return VersionContent(
            size_bytes=len(payload), text=text, storage_key=storage_key, text_status=status
        )
