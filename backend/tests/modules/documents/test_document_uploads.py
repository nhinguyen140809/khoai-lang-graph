"""The size limit of an upload, and the formats that an upload may have."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ByteSize

from khoailanggraph.modules.documents.application.documents import Documents, Upload
from khoailanggraph.modules.documents.application.text_reading import TextReading
from khoailanggraph.modules.documents.domain.document import DocumentFormat
from khoailanggraph.modules.documents.infrastructure.api.upload_reading import (
    UploadedFile,
    UploadReader,
)
from khoailanggraph.modules.documents.infrastructure.extraction.text_extraction import (
    extractors_by_format,
)
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.errors import AppError, ErrorCode

MEGABYTE = 1024 * 1024


class _FakeFile(UploadedFile):
    """An uploaded file that says how much of it was read."""

    def __init__(self, size: int) -> None:
        self.filename: str | None = "notes.txt"
        self.size = size
        self.read_bytes = 0

    async def read(self, size: int = -1) -> bytes:
        self.read_bytes = self.size if size < 0 else min(size, self.size)
        return b"x" * self.read_bytes


async def test_a_file_over_the_limit_is_refused_without_reading_all_of_it() -> None:
    file = _FakeFile(5 * MEGABYTE)

    with pytest.raises(AppError) as refused:
        await UploadReader(ByteSize(MEGABYTE)).read(file)

    assert refused.value.code == ErrorCode.TOO_LARGE
    assert file.read_bytes == MEGABYTE + 1


def test_every_format_of_a_document_has_an_extractor() -> None:
    assert set(extractors_by_format(MEGABYTE)) == set(DocumentFormat)


async def test_a_file_of_another_format_is_refused_with_the_formats_it_may_have() -> None:
    documents = Documents(
        None,  # type: ignore[arg-type]
        files=None,  # type: ignore[arg-type]
        texts=TextReading(extractors_by_format(MEGABYTE), 100),
        clock=None,  # type: ignore[arg-type]
        new_id=uuid4,
    )
    upload = Upload(filename="survey.xlsx", payload=b"PK", title=None, document_id=None)

    with pytest.raises(AppError) as refused:
        await documents.upload(ProjectId(uuid4()), upload)

    assert refused.value.code == ErrorCode.UNSUPPORTED_FORMAT
    assert refused.value.detail == (
        "'xlsx' is not one of ['txt', 'md', 'html', 'json', 'pdf', 'docx']."
    )
