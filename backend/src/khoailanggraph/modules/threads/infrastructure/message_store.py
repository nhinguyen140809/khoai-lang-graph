"""The messages of the threads in the database, over a synchronous session. Each class flushes but
never commits: the caller owns the transaction.

A transaction that numbers something in a thread, or ends a run of it, first takes the lock of the
thread (`lock_thread`) and holds it until it ends. Without one order for all, one transaction that
holds a run and waits for the thread, and another that holds the thread and waits for the run, would
stop each other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.threads.application.message_store import (
    MessageDeliveries,
    ThreadMessageReads,
    ThreadMessageStore,
    ThreadWrites,
)
from khoailanggraph.modules.threads.domain.message import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.infrastructure.message_rows import message_of, row_builder
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.shared.database.numbering import insert_numbered
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy import ColumnElement, Select
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.threads.domain.message import (
        MessageId,
        NewMessage,
        ThreadMessage,
    )
    from khoailanggraph.modules.threads.domain.thread import ThreadStage
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId


def lock_thread(thread_id: ThreadId) -> Select[UUID]:
    """The statement that waits for the other transactions that number something in the thread, and
    keeps new ones waiting until this one ends. Rows that only refer to the thread are still
    written meanwhile. SQLite leaves the lock out: it has one writer at a time."""
    return select(ThreadRow.id).where(ThreadRow.id == thread_id).with_for_update(key_share=True)


class SqlThreadMessageReads(ThreadMessageReads):
    """The messages of the threads as they are read."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def message(self, message_id: MessageId) -> ThreadMessage | None:
        """See the port."""
        row = self._session.get(MessageRow, message_id)
        return None if row is None else message_of(row)

    def latest_messages(self, thread_id: ThreadId, count: int) -> list[ThreadMessage]:
        """See the port."""
        statement = (
            select(MessageRow)
            .where(MessageRow.thread_id == thread_id)
            .order_by(MessageRow.sequence.desc())
            .limit(count)
        )
        return [message_of(row) for row in self._session.scalars(statement)]

    def pending_messages(self, thread_id: ThreadId) -> list[ThreadMessage]:
        """See the port."""
        return self._user_messages(
            MessageRow.thread_id == thread_id, MessageRow.delivery == MessageDelivery.PENDING
        )

    def user_messages_of_run(self, run_id: RunId) -> list[ThreadMessage]:
        """See the port."""
        return self._user_messages(MessageRow.run_id == run_id)

    def user_messages_of_step(self, step_id: UUID) -> list[ThreadMessage]:
        """See the port."""
        return self._user_messages(MessageRow.delivered_in_step_id == step_id)

    def _user_messages(self, *where: ColumnElement[bool]) -> list[ThreadMessage]:
        statement = (
            select(MessageRow)
            .where(MessageRow.author == MessageAuthor.USER, *where)
            .order_by(MessageRow.sequence)
        )
        return [message_of(row) for row in self._session.scalars(statement)]


class SqlMessageDeliveries(MessageDeliveries):
    """What became of the messages of the user, kept on their rows."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def attach_to_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.run_id = run_id
        self._session.flush()

    def mark_started_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.run_id = run_id
            row.delivery = MessageDelivery.STARTED_RUN
        self._session.flush()

    def mark_pending(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.run_id = run_id
            row.delivery = MessageDelivery.PENDING
        self._session.flush()

    def mark_delivered(
        self, message_ids: Collection[MessageId], step_id: UUID | None = None
    ) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.delivery = MessageDelivery.DELIVERED
            row.delivered_in_step_id = step_id
        self._session.flush()

    def detach_from_run(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.run_id = None
            row.delivered_in_step_id = None
        self._session.flush()

    def mark_undelivered(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        for row in self._rows(message_ids):
            row.delivery = MessageDelivery.UNDELIVERED
        self._session.flush()

    def mark_pending_undelivered(self, thread_id: ThreadId) -> None:
        """See the port."""
        waiting = select(MessageRow).where(
            MessageRow.thread_id == thread_id, MessageRow.delivery == MessageDelivery.PENDING
        )
        for row in self._session.scalars(waiting):
            row.delivery = MessageDelivery.UNDELIVERED
        self._session.flush()

    def take_back_from_step(self, step_id: UUID) -> None:
        """See the port."""
        read = select(MessageRow).where(MessageRow.delivered_in_step_id == step_id)
        for row in self._session.scalars(read):
            row.delivery = MessageDelivery.PENDING
            row.delivered_in_step_id = None
        self._session.flush()

    def _rows(self, message_ids: Collection[MessageId]) -> list[MessageRow]:
        if not message_ids:
            return []
        statement = select(MessageRow).where(MessageRow.id.in_(message_ids))
        return list(self._session.scalars(statement))


class SqlThreadWrites(ThreadWrites):
    """The lock, the new messages and the stage of a thread."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_thread(self, thread_id: ThreadId) -> None:
        """See the port."""
        self._session.execute(lock_thread(thread_id))

    def post(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """See the port. The sequence of a message is its place in its thread, from 1, without
        gaps: two requests of one thread may ask for the same number, so the database holds the
        rule that no two messages of a thread share one, and a message that finds its number taken
        is written again with the one after it."""
        self.lock_thread(thread_id)
        last_sequence = select(func.max(MessageRow.sequence)).where(
            MessageRow.thread_id == thread_id
        )
        row = insert_numbered(
            self._session, last_sequence, row_builder(thread_id, message), what="message"
        )
        thread = self._session.get(ThreadRow, thread_id)
        if thread is not None:
            thread.last_message_at = utcnow()
        self._session.flush()
        return message_of(row)

    def record_stage(self, thread_id: ThreadId, stage: ThreadStage) -> None:
        """See the port."""
        thread = self._session.get_one(ThreadRow, thread_id)
        thread.current_stage = stage
        self._session.flush()


def thread_message_store(session: Session) -> ThreadMessageStore:
    """The messages of the threads in the transaction of a synchronous session."""
    return ThreadMessageStore(
        reads=SqlThreadMessageReads(session),
        deliveries=SqlMessageDeliveries(session),
        writes=SqlThreadWrites(session),
    )
