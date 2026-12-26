"""The rules of the documents module, over a repository in memory: uploads, versions, delete,
and who may open a document."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.documents.application.document_access import DocumentAccess
from khoailanggraph.modules.documents.application.document_queries import DocumentQueries
from khoailanggraph.modules.documents.application.documents import Documents, Upload
from khoailanggraph.modules.documents.application.text_reading import TextReading
from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.modules.documents.domain.document import DocumentFormat
from khoailanggraph.modules.documents.infrastructure.extraction.text_extraction import (
    TEXT_EXTRACTORS,
)
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.user_id import UserId
from support.documents import (
    FailingVersionRepository,
    InMemoryDocumentFileStorage,
    InMemoryDocumentRepository,
)

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
MAX_CHARS = 20


class Projects:
    """Opens only the projects of one user."""

    def __init__(self, owner_id: UserId) -> None:
        self.owner_id = owner_id

    async def is_open_to(self, project_id: ProjectId, user_id: UserId) -> bool:
        return user_id == self.owner_id


def _documents(
    repository: InMemoryDocumentRepository, files: InMemoryDocumentFileStorage | None = None
) -> Documents:
    return Documents(
        repository,
        files=files or InMemoryDocumentFileStorage(),
        texts=TextReading(TEXT_EXTRACTORS, MAX_CHARS),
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
    project_id = ProjectId(uuid4())

    version = await _documents(repository).upload(project_id, _upload())

    document = repository.documents[version.document_id]
    assert (version.version, document.latest_version) == (1, 1)
    assert (document.title, document.format) == ("notes.md", DocumentFormat.MD)
    assert version.content.storage_key == "key-0"


async def test_the_text_of_an_upload_is_cut_at_the_most_characters_a_document_keeps() -> None:
    repository = InMemoryDocumentRepository()

    version = await _documents(repository).upload(
        ProjectId(uuid4()), _upload("x" * (MAX_CHARS * 2))
    )

    assert version.content.text == "x" * MAX_CHARS
    assert version.content.size_bytes == MAX_CHARS * 2


async def test_an_upload_that_names_a_document_adds_its_next_version() -> None:
    repository = InMemoryDocumentRepository()
    documents, project_id = _documents(repository), ProjectId(uuid4())
    first = await documents.upload(project_id, _upload())

    second = await documents.upload(project_id, _upload(document_id=first.document_id))

    assert second.version == 2
    assert repository.documents[first.document_id].latest_version == 2


async def test_an_upload_that_names_a_document_of_another_project_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    documents = _documents(repository)
    first = await documents.upload(ProjectId(uuid4()), _upload())

    upload = documents.upload(ProjectId(uuid4()), _upload(document_id=first.document_id))

    assert await _code_of(upload) == ErrorCode.NOT_FOUND


async def test_a_deleted_document_leaves_the_list_and_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    project_id = ProjectId(uuid4())
    version = await _documents(repository).upload(project_id, _upload())
    queries = DocumentQueries(repository)

    await _documents(repository).delete(repository.documents[version.document_id])

    page = await queries.page_of_project(project_id, cursor=0, limit=10)
    assert page.documents == []
    assert await _code_of(queries.with_versions(version.document_id)) == ErrorCode.NOT_FOUND


async def test_a_deleted_document_takes_no_new_version_and_no_second_deletion() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(ProjectId(uuid4()), _upload())
    deleted = repository.documents[version.document_id].deleted(NOW)

    with pytest.raises(AppError) as new_version:
        deleted.after_new_version(None, NOW)
    with pytest.raises(AppError) as second_deletion:
        deleted.deleted(NOW)

    assert new_version.value.code == second_deletion.value.code == ErrorCode.NOT_FOUND


async def test_the_text_of_a_version_is_read_once() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(ProjectId(uuid4()), _upload())

    with pytest.raises(AppError) as raised:
        version.with_text("again")

    assert raised.value.code == ErrorCode.INVALID_STATE
    assert not version.is_text_pending()


async def test_a_document_is_read_at_the_version_asked_for_or_at_its_latest() -> None:
    repository = InMemoryDocumentRepository()
    documents, project_id = _documents(repository), ProjectId(uuid4())
    first = await documents.upload(project_id, _upload("one"))
    await documents.upload(project_id, _upload("two", document_id=first.document_id))
    queries = DocumentQueries(repository)

    latest = await queries.with_versions(first.document_id)
    older = await queries.with_versions(first.document_id, 1)

    assert (latest.chosen.content.text, older.chosen.content.text) == ("two", "one")
    assert [stored.version for stored in latest.versions] == [1, 2]


async def test_a_version_that_was_never_stored_is_not_found() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(ProjectId(uuid4()), _upload())

    with pytest.raises(AppError) as raised:
        await DocumentQueries(repository).with_versions(version.document_id, 9)

    assert raised.value.code == ErrorCode.NOT_FOUND
    assert raised.value.detail == messages.VERSION_NOT_FOUND.format(version=9)


async def test_the_owner_of_the_project_opens_its_document() -> None:
    repository = InMemoryDocumentRepository()
    owner_id, project_id = UserId(uuid4()), ProjectId(uuid4())
    version = await _documents(repository).upload(project_id, _upload())
    access = DocumentAccess(repository, Projects(owner_id).is_open_to)

    document = await access.open_document(version.document_id, owner_id)

    assert document.id == version.document_id


async def test_a_deleted_document_is_not_found_even_for_the_owner() -> None:
    repository = InMemoryDocumentRepository()
    owner_id = UserId(uuid4())
    documents = _documents(repository)
    version = await documents.upload(ProjectId(uuid4()), _upload())
    await documents.delete(repository.documents[version.document_id])
    access = DocumentAccess(repository, Projects(owner_id).is_open_to)

    assert await _code_of(access.open_document(version.document_id, owner_id)) == (
        ErrorCode.NOT_FOUND
    )


async def test_a_document_of_a_project_the_user_may_not_open_is_an_unknown_document() -> None:
    repository = InMemoryDocumentRepository()
    version = await _documents(repository).upload(ProjectId(uuid4()), _upload())
    access = DocumentAccess(repository, Projects(UserId(uuid4())).is_open_to)

    with pytest.raises(AppError) as raised:
        await access.open_document(version.document_id, UserId(uuid4()))

    assert raised.value.detail == messages.DOCUMENT_NOT_FOUND


async def test_the_file_of_a_version_that_could_not_be_kept_is_deleted() -> None:
    files = InMemoryDocumentFileStorage()

    with pytest.raises(RuntimeError):
        await _documents(FailingVersionRepository(), files).upload(ProjectId(uuid4()), _upload())

    assert files.files == {}
