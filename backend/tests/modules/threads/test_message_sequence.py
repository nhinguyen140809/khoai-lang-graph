"""The messages of a thread are numbered in order, two never share a number, and they are read in
that order from the one after a given message."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from khoailanggraph.modules.threads import MessageAuthor, NewMessage
from khoailanggraph.modules.threads.adapters import async_thread_message_store, thread_message_store
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
from khoailanggraph.shared.database import numbering
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ThreadId

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path


A_MESSAGE = NewMessage(author=MessageAuthor.USER, content="A message.")


def _message(thread_id: ThreadId, sequence: int) -> MessageRow:
    return MessageRow(thread_id=thread_id, sequence=sequence, author="user", content="A message.")


@pytest.fixture
async def session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'messages.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as opened:
        yield opened
    await engine.dispose()


def test_two_messages_of_a_thread_never_share_a_sequence() -> None:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    thread_id = ThreadId(uuid4())
    with Session(engine) as session:
        session.add(_message(thread_id, 1))
        session.flush()
        session.add(_message(thread_id, 1))

        with pytest.raises(IntegrityError):
            session.flush()


async def test_a_message_is_numbered_after_the_last_one(session: AsyncSession) -> None:
    thread_id = ThreadId(uuid4())

    writes = async_thread_message_store(session).writes
    first = await writes.post(thread_id, A_MESSAGE)
    second = await writes.post(thread_id, A_MESSAGE)

    assert (first.sequence, second.sequence) == (1, 2)


async def test_a_message_that_finds_its_number_taken_is_written_with_the_next_one(
    session: AsyncSession,
) -> None:
    """Another request wrote number 1 after this one read that the thread had no message."""
    thread_id = ThreadId(uuid4())
    writes = async_thread_message_store(session).writes
    await writes.post(thread_id, A_MESSAGE)

    with patch.object(numbering, "next_number", side_effect=[1, 2]) as asked:
        written = await writes.post(thread_id, A_MESSAGE)

    assert asked.call_count == 2, "number 1 was refused, then the next one was asked for"
    assert written.sequence == 2


def test_the_same_holds_for_the_messages_that_a_run_writes() -> None:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    thread_id = ThreadId(uuid4())
    with Session(engine) as session:
        writes = thread_message_store(session).writes
        writes.post(thread_id, A_MESSAGE)

        with patch.object(numbering, "next_number", side_effect=[1, 2]) as asked:
            written = writes.post(thread_id, A_MESSAGE)

    assert asked.call_count == 2
    assert written.sequence == 2


async def test_the_messages_after_one_are_read_in_order_and_all_of_them_without_one(
    session: AsyncSession,
) -> None:
    thread_id = ThreadId(uuid4())
    store = async_thread_message_store(session)
    posted = [await store.writes.post(thread_id, A_MESSAGE) for _ in range(3)]
    await store.writes.post(ThreadId(uuid4()), A_MESSAGE)

    after_first = await store.reads.messages_after(thread_id, posted[0].id)
    every = await store.reads.messages_after(thread_id, None)

    assert [message.id for message in after_first] == [message.id for message in posted[1:]]
    assert [message.id for message in every] == [message.id for message in posted]
