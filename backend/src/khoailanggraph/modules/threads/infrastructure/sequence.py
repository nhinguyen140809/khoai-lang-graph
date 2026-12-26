"""Numbering the messages of a thread, whatever other requests write meanwhile.

The sequence of a message is its place in its thread, from 1, without gaps. Two requests of one
thread may ask for the same number, so the database holds the rule that no two messages of a thread
share a sequence. A message that finds its number taken is written again with the one after it.

A transaction that numbers something in a thread, or ends a run of it, first takes the lock of the
thread (`lock_thread`) and holds it until it ends. Without one order for all, one transaction that
holds a run and waits for the thread, and another that holds the thread and waits for the run, would
stop each other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.shared.database.numbering import insert_numbered

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import ThreadId


def lock_thread(thread_id: ThreadId) -> Select[UUID]:
    """The statement that waits for the other transactions that number something in the thread, and
    keeps new ones waiting until this one ends. Rows that only refer to the thread are still
    written meanwhile. SQLite leaves the lock out: it has one writer at a time."""
    return select(ThreadRow.id).where(ThreadRow.id == thread_id).with_for_update(key_share=True)


async def add_message(
    session: AsyncSession, thread_id: ThreadId, build: Callable[[int], MessageRow]
) -> MessageRow:
    """Write a message of a thread with the next sequence. `build` makes it for a number, and is
    called again for each attempt."""
    return await session.run_sync(add_message_sync, thread_id, build)


def add_message_sync(
    session: Session, thread_id: ThreadId, build: Callable[[int], MessageRow]
) -> MessageRow:
    """`add_message` for the code that writes through a synchronous session, such as a run."""
    session.execute(lock_thread(thread_id))
    last_sequence = select(func.max(MessageRow.sequence)).where(MessageRow.thread_id == thread_id)
    return insert_numbered(session, last_sequence, build, what="message")
