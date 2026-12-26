"""When the text of an upload is read: during the upload, or by a worker after it for the formats
that a text queue takes."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from khoailanggraph.modules.documents.application.documents import Documents, Upload
from khoailanggraph.modules.documents.application.ports import (
    TextExtractor,
    TextQueue,
    UnreadableFileError,
)
from khoailanggraph.modules.documents.application.text_reading import QueuedTexts, TextReading
from khoailanggraph.modules.documents.domain.document import (
    DocumentFormat,
    DocumentVersion,
    TextStatus,
    UploadedDocument,
)
from khoailanggraph.modules.documents.domain.repositories import QueuedTextRepository
from khoailanggraph.modules.documents.infrastructure.extraction.text_extraction import (
    TEXT_EXTRACTORS,
)
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from support.documents import InMemoryDocumentFileStorage, InMemoryDocumentRepository

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
MAX_CHARS = 20


class InMemoryTextQueue(TextQueue):
    def __init__(self, formats: frozenset[DocumentFormat]) -> None:
        self.formats = formats
        self.version_ids: list[UUID] = []

    async def add(self, version_id: UUID) -> None:
        self.version_ids.append(version_id)


class FakeUnreadableExtractor(TextExtractor):
    def recognizes(self, payload: bytes) -> bool:
        return True

    def plain_text(self, payload: bytes, max_chars: int) -> str:
        raise UnreadableFileError(payload[:max_chars])


class InMemorySyncRepository(QueuedTextRepository):
    """Reads and writes the versions of an in-memory repository, as the worker does."""

    def __init__(self, stored: InMemoryDocumentRepository) -> None:
        self.stored = stored

    def by_id(self, document_id: UUID) -> UploadedDocument | None:
        return self.stored.documents.get(document_id)

    def version_by_id(self, version_id: UUID) -> DocumentVersion | None:
        return next((found for found in self.stored.versions if found.id == version_id), None)

    def save_version(self, version: DocumentVersion) -> None:
        self.stored.versions = [
            version if found.id == version.id else found for found in self.stored.versions
        ]


def _documents(
    repository: InMemoryDocumentRepository,
    files: InMemoryDocumentFileStorage,
    queue: InMemoryTextQueue,
) -> Documents:
    return Documents(
        repository,
        files=files,
        texts=TextReading(TEXT_EXTRACTORS, MAX_CHARS, queue),
        clock=lambda: NOW,
        new_id=uuid4,
    )


def _upload(filename: str, text: str) -> Upload:
    return Upload(filename=filename, payload=text.encode(), title=None, document_id=None)


async def test_a_format_that_the_queue_takes_is_kept_without_text_and_queued() -> None:
    queue = InMemoryTextQueue(frozenset({DocumentFormat.MD}))

    version = await _documents(
        InMemoryDocumentRepository(), InMemoryDocumentFileStorage(), queue
    ).upload(ProjectId(uuid4()), _upload("notes.md", "# Notes"))

    assert version.content.text == ""
    assert version.content.text_status == TextStatus.PENDING
    assert queue.version_ids == [version.id]


async def test_a_format_that_the_queue_does_not_take_is_read_during_the_upload() -> None:
    queue = InMemoryTextQueue(frozenset({DocumentFormat.MD}))

    version = await _documents(
        InMemoryDocumentRepository(), InMemoryDocumentFileStorage(), queue
    ).upload(ProjectId(uuid4()), _upload("notes.txt", "plain notes"))

    assert version.content.text == "plain notes"
    assert version.content.text_status == TextStatus.READY
    assert queue.version_ids == []


async def test_the_worker_reads_the_queued_text_once_and_cuts_it() -> None:
    repository, files = InMemoryDocumentRepository(), InMemoryDocumentFileStorage()
    queue = InMemoryTextQueue(frozenset({DocumentFormat.MD}))
    version = await _documents(repository, files, queue).upload(
        ProjectId(uuid4()), _upload("notes.md", "# Notes " + "x" * MAX_CHARS)
    )
    texts = QueuedTexts(
        InMemorySyncRepository(repository), files.files.__getitem__, TEXT_EXTRACTORS, MAX_CHARS
    )

    texts.read(version.id)
    read_once = repository.versions[0]
    texts.read(version.id)

    assert read_once.content.text_status == TextStatus.READY
    assert read_once.content.text == ("# Notes " + "x" * MAX_CHARS)[:MAX_CHARS]
    assert repository.versions[0] == read_once


async def test_a_queued_file_that_cannot_be_read_is_marked_failed() -> None:
    repository, files = InMemoryDocumentRepository(), InMemoryDocumentFileStorage()
    queue = InMemoryTextQueue(frozenset({DocumentFormat.MD}))
    version = await _documents(repository, files, queue).upload(
        ProjectId(uuid4()), _upload("a.md", "# A")
    )
    extractors = {**TEXT_EXTRACTORS, DocumentFormat.MD: FakeUnreadableExtractor()}
    texts = QueuedTexts(
        InMemorySyncRepository(repository), files.files.__getitem__, extractors, MAX_CHARS
    )

    texts.read(version.id)

    assert repository.versions[0] == replace(
        version, content=replace(version.content, text_status=TextStatus.FAILED)
    )


async def test_the_worker_gives_up_on_a_text_by_marking_it_failed() -> None:
    repository, files = InMemoryDocumentRepository(), InMemoryDocumentFileStorage()
    queue = InMemoryTextQueue(frozenset({DocumentFormat.MD}))
    version = await _documents(repository, files, queue).upload(
        ProjectId(uuid4()), _upload("a.md", "# A")
    )
    texts = QueuedTexts(
        InMemorySyncRepository(repository), files.files.__getitem__, TEXT_EXTRACTORS, MAX_CHARS
    )

    texts.give_up(version.id)

    assert repository.versions[0].content.text_status == TextStatus.FAILED
