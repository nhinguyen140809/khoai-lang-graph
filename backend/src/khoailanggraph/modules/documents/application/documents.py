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
    extension_of,
    given_title,
)
from khoailanggraph.shared.types.errors import AppError, ErrorCode, not_found

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import (
        DocumentFileStore,
        TextExtractor,
    )
    from khoailanggraph.modules.documents.domain.repositories import DocumentWriteRepository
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


class Documents:
    """Adds the uploads of a project as documents or as their new versions, and deletes
    documents. A version is never changed once it is kept."""

    def __init__(  # noqa: PLR0913 - one port for each thing that an upload uses
        self,
        repository: DocumentWriteRepository,
        *,
        files: DocumentFileStore,
        extractors: Mapping[DocumentFormat, TextExtractor],
        max_chars: int,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._repository = repository
        self._files = files
        self._extractors = extractors
        self._max_chars = max_chars
        self._clock = clock
        self._new_id = new_id

    async def upload(self, project_id: UUID, upload: Upload) -> DocumentVersion:
        """Keep the file as the first version of a new document, or as the next version of the
        document that the upload names. The text of the file is cut at the most characters that
        a document keeps. The bytes are dropped again when the version cannot be kept."""
        filename = upload.filename or UNNAMED_FILE
        document_format = self._format_of(filename)
        now = self._clock()
        if upload.document_id is None:
            document = UploadedDocument(
                id=self._new_id(),
                project_id=project_id,
                title=given_title(upload.title) or filename,
                filename=filename,
                format=document_format,
                latest_version=_NO_VERSION,
                created_at=now,
                updated_at=now,
            )
            await self._repository.add(document)
        else:
            found = await self._repository.by_id(upload.document_id)
            if found is None or not found.is_live_in(project_id):
                raise not_found(messages.DOCUMENT_NOT_FOUND)
            document = found.after_new_version(upload.title, now)
            await self._repository.save(document)
        extractor = self._extractors[document_format]
        if not extractor.recognizes(upload.payload):
            message = messages.FORMAT_NOT_RECOGNIZED.format(format=document_format)
            raise AppError(ErrorCode.UNSUPPORTED_FORMAT, message)
        text = extractor.plain_text(upload.payload)[: self._max_chars]
        storage_key = await self._files.save(upload.payload)
        content = VersionContent(size_bytes=len(upload.payload), text=text, storage_key=storage_key)
        try:
            return await self._repository.add_next_version(
                document.id,
                lambda number: DocumentVersion(
                    id=self._new_id(),
                    document_id=document.id,
                    version=number,
                    content=content,
                    created_at=now,
                ),
            )
        except BaseException:
            await self._files.delete(storage_key)
            raise

    async def delete(self, document: UploadedDocument) -> None:
        """Leave the document out of the lists; its versions stay stored."""
        await self._repository.save(document.deleted(self._clock()))

    def _format_of(self, filename: str) -> DocumentFormat:
        """The format of the file when the documents can read it; `422 unsupported_format`
        otherwise."""
        document_format = DocumentFormat.of_filename(filename)
        if document_format is None or document_format not in self._extractors:
            message = messages.FORMAT_UNSUPPORTED.format(
                extension=extension_of(filename) or filename,
                formats=[str(known) for known in self._extractors],
            )
            raise AppError(ErrorCode.UNSUPPORTED_FORMAT, message)
        return document_format
