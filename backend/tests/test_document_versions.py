"""The versions of a document are numbered in order, also when two uploads arrive together."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from khoailanggraph.modules.documents.domain.document import (
    DocumentFormat,
    DocumentVersion,
    UploadedDocument,
    VersionContent,
)
from khoailanggraph.modules.documents.infrastructure.repositories import SqlDocumentRepository
from khoailanggraph.modules.documents.infrastructure.tables import DocumentVersionRow
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from pathlib import Path
    from uuid import UUID

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
CONTENT = VersionContent(size_bytes=7, text="# Notes", storage_key="notes.bin")


@pytest.fixture
async def session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'documents.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as opened:
        yield opened
    await engine.dispose()


def _version_of(document_id: UUID) -> Callable[[int], DocumentVersion]:
    return lambda number: DocumentVersion(
        id=uuid4(), document_id=document_id, version=number, content=CONTENT, created_at=NOW
    )


async def _new_document(repository: SqlDocumentRepository) -> UUID:
    document = UploadedDocument(
        id=uuid4(),
        project_id=ProjectId(uuid4()),
        title="Notes",
        filename="notes.md",
        format=DocumentFormat.MD,
        latest_version=0,
        created_at=NOW,
        updated_at=NOW,
    )
    await repository.add(document)
    await repository.add_next_version(document.id, _version_of(document.id))
    return document.id


async def test_a_version_that_finds_its_number_taken_is_written_with_the_next_one(
    session: AsyncSession,
) -> None:
    """Another upload wrote version 2 after this one read that the latest version was 1."""
    repository = SqlDocumentRepository(session)
    document_id = await _new_document(repository)
    await session.execute(
        insert(DocumentVersionRow).values(
            id=uuid4(),
            document_id=document_id,
            version=2,
            size_bytes=0,
            text_extract="",
            storage_key="taken.bin",
        )
    )

    written = await repository.add_next_version(document_id, _version_of(document_id))

    assert written.version == 3
    assert [stored.version for stored in await repository.versions_of(document_id)] == [1, 2, 3]
    document = await repository.by_id(document_id)
    assert document is not None
    assert document.latest_version == 3
