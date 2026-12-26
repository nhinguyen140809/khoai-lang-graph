"""The messages of the threads in a request: each operation runs the synchronous one on the
connection of the asynchronous session, in the same transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.threads.application.message_store import (
    AsyncMessageDeliveries,
    AsyncThreadMessageReads,
    AsyncThreadMessageStore,
    AsyncThreadWrites,
)
from khoailanggraph.modules.threads.infrastructure.message_rows import message_of
from khoailanggraph.modules.threads.infrastructure.message_store import (
    SqlThreadMessageReads,
    lock_thread,
    thread_message_store,
)
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
from khoailanggraph.shared.database.paging import fetch_page

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.threads.domain.message import (
        MessageId,
        NewMessage,
        ThreadMessage,
    )
    from khoailanggraph.modules.threads.domain.thread import ThreadStage
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId


class AsyncSqlThreadMessageReads(AsyncThreadMessageReads):
    """`SqlThreadMessageReads` in a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def message(self, message_id: MessageId) -> ThreadMessage | None:
        """See the port."""
        return await self._db.run_sync(
            lambda session: SqlThreadMessageReads(session).message(message_id)
        )

    async def page_of_thread(
        self, thread_id: ThreadId, *, cursor: int, limit: int
    ) -> tuple[list[ThreadMessage], int | None]:
        """See the port."""
        statement = (
            select(MessageRow)
            .where(MessageRow.thread_id == thread_id)
            .order_by(MessageRow.sequence)
        )
        rows, next_cursor = await fetch_page(self._db, statement, cursor=cursor, limit=limit)
        return [message_of(row) for row in rows], next_cursor

    async def latest_messages(self, thread_id: ThreadId, count: int) -> list[ThreadMessage]:
        """See the port."""
        return await self._db.run_sync(
            lambda session: SqlThreadMessageReads(session).latest_messages(thread_id, count)
        )

    async def pending_messages(self, thread_id: ThreadId) -> list[ThreadMessage]:
        """See the port."""
        return await self._db.run_sync(
            lambda session: SqlThreadMessageReads(session).pending_messages(thread_id)
        )


class AsyncSqlMessageDeliveries(AsyncMessageDeliveries):
    """The changes of the deliveries of `thread_message_store` in a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def attach_to_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.attach_to_run(
                message_ids, run_id
            )
        )

    async def mark_started_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.mark_started_run(
                message_ids, run_id
            )
        )

    async def mark_pending(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.mark_pending(
                message_ids, run_id
            )
        )

    async def mark_delivered(
        self, message_ids: Collection[MessageId], step_id: UUID | None = None
    ) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.mark_delivered(
                message_ids, step_id
            )
        )

    async def detach_from_run(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.detach_from_run(message_ids)
        )

    async def mark_undelivered(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.mark_undelivered(message_ids)
        )

    async def mark_pending_undelivered(self, thread_id: ThreadId) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.mark_pending_undelivered(
                thread_id
            )
        )

    async def take_back_from_step(self, step_id: UUID) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).deliveries.take_back_from_step(step_id)
        )


class AsyncSqlThreadWrites(AsyncThreadWrites):
    """The writes of `thread_message_store` in a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def lock_thread(self, thread_id: ThreadId) -> None:
        """See the port."""
        await self._db.execute(lock_thread(thread_id))

    async def post(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """See the port."""
        return await self._db.run_sync(
            lambda session: thread_message_store(session).writes.post(thread_id, message)
        )

    async def record_stage(self, thread_id: ThreadId, stage: ThreadStage) -> None:
        """See the port."""
        await self._db.run_sync(
            lambda session: thread_message_store(session).writes.record_stage(thread_id, stage)
        )


def async_thread_message_store(db: AsyncSession) -> AsyncThreadMessageStore:
    """The messages of the threads in the transaction of a request."""
    return AsyncThreadMessageStore(
        reads=AsyncSqlThreadMessageReads(db),
        deliveries=AsyncSqlMessageDeliveries(db),
        writes=AsyncSqlThreadWrites(db),
    )
