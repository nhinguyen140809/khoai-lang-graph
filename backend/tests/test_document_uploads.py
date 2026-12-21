"""The size limit of an upload comes from what the uploads are created with."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from pydantic import ByteSize

from khoailanggraph.features.documents.uploads import DocumentUploads
from khoailanggraph.platform.file_store import FileStore
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession

MEGABYTE = 1024 * 1024


class _FakeFile:
    """An uploaded file that says how much of it was read."""

    def __init__(self, size: int) -> None:
        self.filename: str | None = "notes.txt"
        self.size = size
        self.read_bytes = 0

    async def read(self, size: int = -1) -> bytes:
        self.read_bytes = self.size if size < 0 else min(size, self.size)
        return b"x" * self.read_bytes


async def test_a_file_over_the_limit_is_refused_without_reading_all_of_it(tmp_path: Path) -> None:
    uploads = DocumentUploads(
        cast("AsyncSession", None), FileStore(tmp_path), max_size=ByteSize(MEGABYTE), max_chars=100
    )
    file = _FakeFile(5 * MEGABYTE)

    with pytest.raises(AppError) as refused:
        await uploads.save(uuid4(), file, title=None, first_version_id=None)

    assert refused.value.code == ErrorCode.TOO_LARGE
    assert file.read_bytes == MEGABYTE + 1
