"""Taking in the file of an upload, up to a size."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.features.documents import service
from khoailanggraph.features.documents.messages import UPLOAD_TOO_LARGE
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from uuid import UUID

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

    def __init__(self, session: AsyncSession, store: FileStore, max_megabytes: int) -> None:
        self._session = session
        self._store = store
        self._max_megabytes = max_megabytes

    async def save(
        self,
        project_id: UUID,
        file: UploadedFile,
        *,
        title: str | None,
        first_version_id: UUID | None,
    ) -> DocumentDetail:
        """Store the file as a new document, or as the next version of an existing one."""
        limit = self._max_megabytes * 1024 * 1024
        payload = await file.read(limit + 1)
        if len(payload) > limit:
            msg = UPLOAD_TOO_LARGE.format(megabytes=self._max_megabytes)
            raise AppError(ErrorCode.TOO_LARGE, msg)
        return await service.save_document(
            self._session,
            store=self._store,
            project_id=project_id,
            filename=file.filename or UNNAMED_FILE,
            title=title,
            payload=payload,
            first_version_id=first_version_id,
        )
