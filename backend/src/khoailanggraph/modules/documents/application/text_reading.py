"""Reading the plain text of the uploads: during the upload, or by a worker after it for the
formats that the text queue takes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from anyio import to_thread

from khoailanggraph.modules.documents.application.ports import UnreadableFileError
from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.modules.documents.domain.document import (
    DocumentFormat,
    TextStatus,
    extension_of,
)
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import (
        ReadFile,
        TextExtractor,
        TextQueue,
    )
    from khoailanggraph.modules.documents.domain.document import DocumentVersion
    from khoailanggraph.modules.documents.domain.repositories import QueuedTextRepository


class TextReading:
    """Checks that an upload is a file of its format, and reads its text: now, off the event
    loop, or later when the text queue takes the format."""

    def __init__(
        self,
        extractors: Mapping[DocumentFormat, TextExtractor],
        max_chars: int,
        queue: TextQueue | None = None,
    ) -> None:
        self._extractors = extractors
        self._max_chars = max_chars
        # None when no worker reads texts: every text is read during the upload.
        self._queue = queue

    def format_of(self, filename: str) -> DocumentFormat:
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

    def ensure_recognized(self, document_format: DocumentFormat, payload: bytes) -> None:
        """Refuse with `422 unsupported_format` bytes that are not a file of the format."""
        if not self._extractors[document_format].recognizes(payload):
            message = messages.FORMAT_NOT_RECOGNIZED.format(format=document_format)
            raise AppError(ErrorCode.UNSUPPORTED_FORMAT, message)

    async def text_at_upload(
        self, document_format: DocumentFormat, payload: bytes
    ) -> tuple[str, TextStatus]:
        """The text of the file read now, `READY`; or no text yet, `PENDING`, when a worker reads
        the text of the format after the upload."""
        if self._queue is not None and document_format in self._queue.formats:
            return "", TextStatus.PENDING
        return await self._text_now(document_format, payload), TextStatus.READY

    async def _text_now(self, document_format: DocumentFormat, payload: bytes) -> str:
        """The text of the file, read in a thread so that the event loop goes on serving;
        `422 unsupported_format` when it cannot be read."""
        extractor = self._extractors[document_format]
        try:
            text = await to_thread.run_sync(extractor.plain_text, payload, self._max_chars)
        except UnreadableFileError as unreadable:
            message = messages.FILE_UNREADABLE.format(format=document_format)
            raise AppError(ErrorCode.UNSUPPORTED_FORMAT, message) from unreadable
        return text[: self._max_chars]

    async def queue(self, version: DocumentVersion) -> None:
        """Have a worker read the text of a version that was kept without it."""
        if self._queue is not None and version.content.text_status == TextStatus.PENDING:
            await self._queue.add(version.id)


class QueuedTexts:
    """Reads, in a worker, the text of the versions that were kept without it."""

    def __init__(
        self,
        repository: QueuedTextRepository,
        read_file: ReadFile,
        extractors: Mapping[DocumentFormat, TextExtractor],
        max_chars: int,
    ) -> None:
        self._repository = repository
        self._read_file = read_file
        self._extractors = extractors
        self._max_chars = max_chars

    def read(self, version_id: UUID) -> None:
        """Read the text of the version and keep it, or mark it failed when the file cannot be
        read; a version that is gone or read already is left as it is, so that a job done twice
        does no harm."""
        version = self._repository.version_by_id(version_id)
        if version is None or version.content.text_status != TextStatus.PENDING:
            return
        document = self._repository.by_id(version.document_id)
        if document is None:
            return
        extractor = self._extractors[document.format]
        try:
            text = extractor.plain_text(
                self._read_file(version.content.storage_key), self._max_chars
            )
        except UnreadableFileError:
            self._repository.save_version(version.without_text())
            return
        self._repository.save_version(version.with_text(text[: self._max_chars]))

    def give_up(self, version_id: UUID) -> None:
        """Mark the text of the version as one that could not be read."""
        version = self._repository.version_by_id(version_id)
        if version is not None and version.content.text_status == TextStatus.PENDING:
            self._repository.save_version(version.without_text())
