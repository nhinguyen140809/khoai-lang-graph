"""Reading the file of an upload request, up to a size in bytes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.shared.quantities.size import size_text
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from pydantic import ByteSize


class UploadedFile(Protocol):
    """A file that arrives with a request."""

    filename: str | None

    async def read(self, size: int = -1) -> bytes:
        """The next bytes of the file, at most `size` of them."""
        ...


class UploadReader:
    """Reads the file of an upload, up to the largest size that an upload may have."""

    def __init__(self, max_size: ByteSize) -> None:
        self._max_size = max_size

    async def read(self, file: UploadedFile) -> bytes:
        """The bytes of the file. A file over the size is refused with `too_large` after
        reading one byte more than the size, never the whole file."""
        payload = await file.read(self._max_size + 1)
        if len(payload) > self._max_size:
            limit = size_text(self._max_size)
            raise AppError(ErrorCode.TOO_LARGE, messages.UPLOAD_TOO_LARGE.format(limit=limit))
        return payload
