"""The rules of the documents module, over a repository in memory: uploads, versions, delete,
and who may open a document."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.documents.application.document_access import DocumentAccess
from khoailanggraph.modules.documents.application.document_queries import DocumentQueries
from khoailanggraph.modules.documents.application.documents import Documents, Upload
from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.modules.documents.domain.document import (
    DocumentFormat,
    DocumentPage,
    DocumentVersion,
    UploadedDocument,
)
from khoailanggraph.modules.documents.infrastructure.text_extraction import TEXT_EXTRACTORS
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
MAX_CHARS = 20


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self.documents: dict[UUID, UploadedDocument] = {}
        self.versions: list[DocumentVersion] = []

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        return self.documents.get(document_id)

    async def page_of_project(self, project_id: UUID, *, cursor: int, limit: int) -> DocumentPage:
        live = [document for document in self.documents.values() if document.is_live_in(project_id)]
        page = live[cursor : cursor + limit]
        more = cursor + limit < len(live)
        return DocumentPage(documents=page, next_cursor=cursor + limit if more else None)

    async def versions_of(self, document_id: UUID) -> Sequence[DocumentVersion]:
        return sorted(
            (stored for stored in self.versions if stored.document_id == document_id),
            key=lambda stored: stored.version,
        )

    async def add(self, document: UploadedDocument) -> None:
        self.documents[document.id] = document

    async def save(self, document: UploadedDocument) -> None:
        self.documents[document.id] = document

    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        stored = await self.versions_of(document_id)
        version = build(stored[-1].version + 1 if stored else 1)
        self.versions.append(version)
        document = self.documents[document_id]
        latest = max(document.latest_version, version.version)
        self.documents[document_id] = replace(document, latest_version=latest)
        return version


class Projects:
    """Opens only the projects of one user."""

    def __init__(self, owner_id: UUID) -> None:
        self.owner_id = owner_id

    async def is_open_to(self, project_id: UUID, user_id: UUID) -> bool:
        return user_id == self.owner_id


class InMemoryFileStore:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, content: bytes) -> str:
        key = f"key-{len(self.files)}"
        self.files[key] = content
        return key

    async def delete(self, key: str) -> None:
        self.files.pop(key, None)


def _documents(
    repository: InMemoryDocumentRepository, files: InMemoryFileStore | None = None
) -> Documents:
    return Documents(
        repository,
        files=files or InMemoryFileStore(),
        extractors=TEXT_EXTRACTORS,
        max_chars=MAX_CHARS,
        clock=lambda: NOW,
        new_id=uuid4,
    )


def _upload(
    text: str = "# Notes", *, filename: str = "notes.md", document_id: UUID | None = None
) -> Upload:
    return Upload(filename=filename, payload=text.encode(), title=None, document_id=document_id)


async def _code_of(call: object) -> ErrorCode:
    with pytest.raises(AppError) as raised:
        await call  # type: ignore[misc]
    return raised.value.code


async def test_a_first_upload_is_version_1_of_a_new_document_titled_after_its_file() -> None:
    repository = InMemoryDocumentRepository()
    project_id = uuid4()

    version = await _documents(repository).upload(project_id, _upload())

    document = repository.documents[version.document_id]
    assert (version.version, document.latest_version) == (1, 1)
    assert (document.title, document.format) == ("notes.md", DocumentFormat.MD)
    assert version.content.storage_key == "key-0"


async def test_the_text_of_an_upload_is_cut_at_the_most_characters_a_document_keeps() -> None:
    repository = InMemoryDocumentRepository()

    version = await _documents(repository).upload(uuid4(), _upload("x" * (MAX_CHARS * 2)))

    assert version.content.text == "x" * MAX_CHARS
    assert version.content.size_bytes == MAX_CHARS * 2


async def test_an_upload_that_names_a_document_adds_its_next_version() -> None:
    repository = InMemoryDocumentRepository()
    documents, project_id = _documents(repository), uuid4()
    first = await documents.upload(project_id, _upload())

    second = await documents.upload(project_id, _upload(document_id=first.document_id))

    assert second.version == 2
    assert repository.documents[first.document_id].latest_version == 2


async def test_an_upload_that_names_a_document_of_another_project_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    documents = _documents(repository)
    first = await documents.upload(uuid4(), _upload())

    upload = documents.upload(uuid4(), _upload(document_id=first.document_id))

    assert await _code_of(upload) == ErrorCode.NOT_FOUND


async def test_a_deleted_document_leaves_the_list_and_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    project_id = uuid4()
    version = await _documents(repository).upload(project_id, _upload())
    queries = DocumentQueries(repository)

    await _documents(repository).delete(repository.documents[version.document_id])

    page = await queries.page_of_project(project_id, cursor=0, limit=10)
    assert page.documents == []
    assert await _code_of(queries.with_versions(version.document_id)) == ErrorCode.NOT_FOUND


async def test_a_document_is_read_at_the_version_asked_for_or_at_its_latest() -> None:
    repository = InMemoryDocumentRepository()
    documents, project_id = _documents(repository), uuid4()
    first = await documents.upload(project_id, _upload("one"))
    await documents.upload(project_id, _upload("two", document_id=first.document_id))
    queries = DocumentQueries(repository)

    latest = await queries.with_versions(first.document_id)
    older = await queries.with_versions(first.document_id, 1)

    assert (latest.chosen.content.text, older.chosen.content.text) == ("two", "one")
    assert [stored.version for stored in latest.versions] == [1, 2]


async def test_a_version_that_was_never_stored_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(uuid4(), _upload())

    with pytest.raises(AppError) as raised:
        await DocumentQueries(repository).with_versions(version.document_id, 9)

    assert raised.value.code == ErrorCode.NOT_FOUND
    assert raised.value.detail == messages.VERSION_NOT_FOUND.format(version=9)


async def test_the_owner_of_the_project_opens_its_document() -> None:
    repository = InMemoryDocumentRepository()
    owner_id, project_id = uuid4(), uuid4()
    version = await _documents(repository).upload(project_id, _upload())
    access = DocumentAccess(repository, Projects(owner_id).is_open_to)

    document = await access.open_document(version.document_id, owner_id)

    assert document.id == version.document_id


async def test_a_deleted_document_is_not_found_even_for_the_owner() -> None:
    repository = InMemoryDocumentRepository()
    owner_id = uuid4()
    documents = _documents(repository)
    version = await documents.upload(uuid4(), _upload())
    await documents.delete(repository.documents[version.document_id])
    access = DocumentAccess(repository, Projects(owner_id).is_open_to)

    assert await _code_of(access.open_document(version.document_id, owner_id)) == (
        ErrorCode.NOT_FOUND
    )


async def test_a_document_of_a_project_the_user_may_not_open_is_an_unknown_document() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(uuid4(), _upload())
    access = DocumentAccess(repository, Projects(uuid4()).is_open_to)

    with pytest.raises(AppError) as raised:
        await access.open_document(version.document_id, uuid4())

    assert raised.value.detail == messages.DOCUMENT_NOT_FOUND


class FailingVersionRepository(InMemoryDocumentRepository):
    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        raise RuntimeError(document_id)


async def test_the_file_of_a_version_that_could_not_be_kept_is_deleted() -> None:
    files = InMemoryFileStore()

    with pytest.raises(RuntimeError):
        await _documents(FailingVersionRepository(), files).upload(uuid4(), _upload())

    assert files.files == {}
