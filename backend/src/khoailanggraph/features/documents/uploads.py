"""Taking in the file of an upload, up to a size in bytes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.features.documents import messages, service
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.size import size_text

if TYPE_CHECKING:
    from uuid import UUID

    from pydantic import ByteSize
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.documents.schemas import DocumentDetail
    from khoailanggraph.platform.file_store import FileStore

UNNAMED_FILE = "untitled.txt"


class UploadedFile(Protocol):
    """A file that arrives with a request."""

    filename: str | None

    async def read(self, size: int = -1) -> bytes:
        """The next bytes of the file, at most `size` of them."""
        ...


class DocumentUploads:
    """Stores uploaded files as versions of documents."""

    def __init__(
        self, session: AsyncSession, store: FileStore, *, max_size: ByteSize, max_chars: int
    ) -> None:
        self._session = session
        self._store = store
        self._max_size = max_size
        self._max_chars = max_chars

    async def save(
        self,
        project_id: UUID,
        file: UploadedFile,
        *,
        title: str | None,
        first_version_id: UUID | None,
    ) -> DocumentDetail:
        """Store the file as a new document, or as the next version of an existing one."""
        payload = await file.read(self._max_size + 1)
        if len(payload) > self._max_size:
            msg = messages.UPLOAD_TOO_LARGE.format(limit=size_text(self._max_size))
            raise AppError(ErrorCode.TOO_LARGE, msg)
        return await service.save_document(
            self._session,
            store=self._store,
            project_id=project_id,
            filename=file.filename or UNNAMED_FILE,
            title=title,
            payload=payload,
            max_chars=self._max_chars,
            first_version_id=first_version_id,
        )
