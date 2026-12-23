"""What the documents need from outside the module; the infrastructure, another module or the
composition root gives each of them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID


class DocumentFileStore(Protocol):
    """Where the bytes of the uploads are kept, each under a key that the store gives."""

    async def save(self, content: bytes) -> str:
        """Keep the bytes and return their key."""
        ...

    async def delete(self, key: str) -> None:
        """Drop the bytes of the key; a key that is gone already is no error."""
        ...


# Reads the plain text of a file of one format, with its lines kept, so that headings, lists and
# tables can still be read.
type TextExtractor = Callable[[bytes], str]

# Whether the user, the second argument, may open the project, the first one.
type IsProjectOpen = Callable[[UUID, UUID], Awaitable[bool]]
