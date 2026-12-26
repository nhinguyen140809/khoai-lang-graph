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

from khoailanggraph.modules.threads.application.message_changes import (
    ThreadActivityWrites,
    UserMessageDeliveries,
)
from khoailanggraph.modules.threads.application.message_store import (
    ThreadMessageReads,
    ThreadMessageStore,
)
from khoailanggraph.modules.threads.domain.message import MessageAuthor, MessageDelivery, MessageId
from khoailanggraph.modules.threads.domain.repositories import (
    ThreadActivityRepository,
    UserMessageRepository,
)
from khoailanggraph.modules.threads.domain.thread_user_message import ThreadUserMessage
from khoailanggraph.modules.threads.infrastructure.message_rows import message_of, row_builder
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.modules.threads.infrastructure.thread_rows import thread_of
from khoailanggraph.shared.database.numbering import insert_numbered
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy import ColumnElement, Select
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.threads.domain.message import (
        NewMessage,
        ThreadMessage,
    )
    from khoailanggraph.modules.threads.domain.thread import Thread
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


class SqlUserMessageRepository(UserMessageRepository):
    """The messages of the users in the table of the messages, as their delivery changes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def of_ids(self, message_ids: Collection[MessageId]) -> list[ThreadUserMessage]:
        """See the port."""
        if not message_ids:
            return []
        return self._user_messages(MessageRow.id.in_(message_ids))

    def pending_in_thread(self, thread_id: ThreadId) -> list[ThreadUserMessage]:
        """See the port."""
        return self._user_messages(
            MessageRow.thread_id == thread_id, MessageRow.delivery == MessageDelivery.PENDING
        )

    def read_in_step(self, step_id: UUID) -> list[ThreadUserMessage]:
        """See the port."""
        return self._user_messages(MessageRow.delivered_in_step_id == step_id)

    def save(self, message: ThreadUserMessage) -> None:
        """See the port."""
        row = self._session.get_one(MessageRow, message.id)
        row.delivery = message.delivery
        row.run_id = message.run_id
        row.delivered_in_step_id = message.delivered_in_step_id
        self._session.flush()

    def _user_messages(self, *where: ColumnElement[bool]) -> list[ThreadUserMessage]:
        statement = (
            select(MessageRow)
            .where(
                MessageRow.author == MessageAuthor.USER, MessageRow.delivery.is_not(None), *where
            )
            .order_by(MessageRow.sequence)
        )
        return [_user_message_of(row) for row in self._session.scalars(statement)]


def _user_message_of(row: MessageRow) -> ThreadUserMessage:
    if row.delivery is None:
        msg = "a message of a user without a delivery"
        raise ValueError(msg)
    return ThreadUserMessage(
        id=MessageId(row.id),
        delivery=row.delivery,
        run_id=row.run_id,
        delivered_in_step_id=row.delivered_in_step_id,
    )


class SqlThreadActivityRepository(ThreadActivityRepository):
    """The lock of a thread, its new messages, and the time of its latest message and its stage
    in the table of the threads."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, thread_id: ThreadId) -> None:
        """See the port."""
        self._session.execute(lock_thread(thread_id))

    def by_id(self, thread_id: ThreadId) -> Thread | None:
        """See the port."""
        row = self._session.get(ThreadRow, thread_id)
        return None if row is None else thread_of(row)

    def save_activity(self, thread: Thread) -> None:
        """See the port."""
        row = self._session.get_one(ThreadRow, thread.id)
        row.last_message_at = thread.last_message_at
        row.current_stage = thread.current_stage
        self._session.flush()

    def add_message(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """See the port. The sequence of a message is its place in its thread, from 1, without
        gaps: two requests of one thread may ask for the same number, so the database holds the
        rule that no two messages of a thread share one, and a message that finds its number taken
        is written again with the one after it."""
        last_sequence = select(func.max(MessageRow.sequence)).where(
            MessageRow.thread_id == thread_id
        )
        row = insert_numbered(
            self._session, last_sequence, row_builder(thread_id, message), what="message"
        )
        return message_of(row)


def thread_message_store(session: Session) -> ThreadMessageStore:
    """The messages of the threads in the transaction of a synchronous session."""
    return ThreadMessageStore(
        reads=SqlThreadMessageReads(session),
        deliveries=UserMessageDeliveries(SqlUserMessageRepository(session)),
        writes=ThreadActivityWrites(SqlThreadActivityRepository(session), clock=utcnow),
    )
