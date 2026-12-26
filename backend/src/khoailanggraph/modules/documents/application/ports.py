"""What the documents need from outside the module; the infrastructure, another module or the
composition root gives each of them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.documents.domain.document import DocumentFormat
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class DocumentFileStorage(Protocol):
    """Where the bytes of the uploads are kept, each under a key that the store gives."""

    async def save(self, content: bytes) -> str:
        """Keep the bytes and return their key."""
        ...

    async def delete(self, key: str) -> None:
        """Drop the bytes of the key; a key that is gone already is no error."""
        ...


class UnreadableFileError(Exception):
    """The bytes look like a file of the format, but its text cannot be read: the file is
    damaged, locked by a password, or larger once unpacked than an upload may be."""


class TextExtractor(Protocol):
    """Reads the files of one format: it tells whether some bytes are such a file, and reads
    their plain text with the lines kept, so that headings, lists and tables can still be read."""

    def recognizes(self, payload: bytes) -> bool:
        """Whether the bytes are a file of the format, whatever the name of the file says."""
        ...

    def plain_text(self, payload: bytes, max_chars: int) -> str:
        """At most `max_chars` of the plain text of the file; the extractor may stop reading the
        file once it has them. Raises `UnreadableFileError` when the text cannot be read."""
        ...


class TextQueue(Protocol):
    """Has the text of some formats read after the upload, by a worker, so that a file that is
    slow to read keeps no request waiting."""

    # The formats whose text is read after the upload; the others are read during it.
    formats: frozenset[DocumentFormat]

    async def add(self, version_id: UUID) -> None:
        """Have the text of the version read once the transaction of the upload commits."""
        ...


# The bytes kept under a key of the file storage, for a caller that does not await.
type FileReader = Callable[[str], bytes]

# The check of whether a user, the second argument, may open a project, the first one.
type ProjectAccessCheck = Callable[[ProjectId, UserId], Awaitable[bool]]
