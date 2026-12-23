"""The versions of a document are numbered in order, also when two uploads arrive together."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from khoailanggraph.features.documents import service
from khoailanggraph.features.documents.models import DocumentVersionRow, SourceDocumentRow
from khoailanggraph.platform.db import Base
from khoailanggraph.platform.file_store import FileStore

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path
    from uuid import UUID

MAX_CHARS = 1000


@pytest.fixture
async def session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'documents.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as opened:
        yield opened
    await engine.dispose()


async def _upload(
    session: AsyncSession, store: FileStore, project_id: UUID, document_id: UUID | None
) -> UUID:
    detail = await service.save_document(
        session,
        store=store,
        project_id=project_id,
        filename="notes.md",
        title=None,
        payload=b"# Notes",
        max_chars=MAX_CHARS,
        first_version_id=document_id,
    )
    return detail.id


async def test_a_version_that_finds_its_number_taken_is_written_with_the_next_one(
    session: AsyncSession, tmp_path: Path
) -> None:
    """Another upload wrote version 2 after this one read that the latest version was 1."""
    store = FileStore(tmp_path / "files")
    project_id = uuid4()
    document_id = await _upload(session, store, project_id, None)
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

    await _upload(session, store, project_id, document_id)

    numbers = await session.scalars(
        select(DocumentVersionRow.version)
        .where(DocumentVersionRow.document_id == document_id)
        .order_by(DocumentVersionRow.version)
    )
    assert list(numbers) == [1, 2, 3]
    document = await session.get(SourceDocumentRow, document_id)
    assert document is not None
    assert document.latest_version == 3
