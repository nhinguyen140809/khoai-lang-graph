"""What the documents need from outside the module; the infrastructure, another module or the
composition root gives each of them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

# Keeps the bytes of an upload and returns the key they are found by.
type SaveFile = Callable[[bytes], Awaitable[str]]

# Reads the plain text of a file of one format, with its lines kept, so that headings, lists and
# tables can still be read.
type TextExtractor = Callable[[bytes], str]

# Whether the user, the second argument, may open the project, the first one.
type IsProjectOpen = Callable[[UUID, UUID], Awaitable[bool]]
