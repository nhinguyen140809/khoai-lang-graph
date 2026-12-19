"""Numbering the messages of a thread, whatever other requests write meanwhile.

The sequence of a message is its place in its thread, from 1, without gaps. Two requests of one
thread may both read the last number and both write the next one, so the database holds the rule
(no two messages of a thread share a sequence) and a message that finds its number taken is written
again with the one after it.

A transaction that numbers something in a thread, or ends a run of it, first takes the turn of the
thread (`thread_turn`) and holds it until it ends. Without one order for all, one transaction that
holds a run and waits for the thread, and another that holds the thread and waits for the run, would
stop each other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from khoailanggraph.domain.errors import NotNumberedError
from khoailanggraph.features.threads.models import MessageRow, ThreadRow

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

# How many times a message is written again when another message took its sequence.
MESSAGE_SEQUENCE_ATTEMPTS = 8


def thread_turn(thread_id: UUID) -> Select[UUID]:
    """The statement that waits for the other transactions that number something in the thread, and
    keeps new ones waiting until this one ends. Rows that only refer to the thread are still
    written meanwhile. SQLite leaves the lock out: it has one writer at a time."""
    return select(ThreadRow.id).where(ThreadRow.id == thread_id).with_for_update(key_share=True)


async def add_message(
    session: AsyncSession, thread_id: UUID, build: Callable[[int], MessageRow]
) -> MessageRow:
    """Write a message of a thread with the next sequence. `build` makes it for a number, and is
    called again for each attempt."""
    await session.execute(thread_turn(thread_id))
    for _attempt in range(MESSAGE_SEQUENCE_ATTEMPTS):
        top = await session.scalar(
            select(func.max(MessageRow.sequence)).where(MessageRow.thread_id == thread_id)
        )
        row = build(int(top or 0) + 1)
        try:
            async with session.begin_nested():
                session.add(row)
        except IntegrityError:
            continue
        return row
    raise NotNumberedError("message")  # noqa: EM101 - older than the rule


def add_message_sync(
    session: Session, thread_id: UUID, build: Callable[[int], MessageRow]
) -> MessageRow:
    """`add_message` for the code that writes through a synchronous session, such as a run."""
    session.execute(thread_turn(thread_id))
    for _attempt in range(MESSAGE_SEQUENCE_ATTEMPTS):
        top = session.scalar(
            select(func.max(MessageRow.sequence)).where(MessageRow.thread_id == thread_id)
        )
        row = build(int(top or 0) + 1)
        try:
            with session.begin_nested():
                session.add(row)
        except IntegrityError:
            continue
        return row
    raise NotNumberedError("message")  # noqa: EM101 - older than the rule
