"""What the runs and the assistant read and write in a thread, in the transaction of the caller: its
messages, what became of the messages of the user, the stage that the thread reached, and its lock.

A run walks with a synchronous session and a request with an asynchronous one, so each port comes
in both forms, with the same operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from khoailanggraph.modules.threads.domain.message import (
        MessageId,
        NewMessage,
        ThreadMessage,
    )
    from khoailanggraph.modules.threads.domain.thread import ThreadStage
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId


class ThreadMessageReads(Protocol):
    """The messages of the threads as they are read. Every list is in the order the messages were
    sent, unless it says otherwise."""

    def message(self, message_id: MessageId) -> ThreadMessage | None:
        """The message with this id; None when there is none."""
        ...

    def latest_messages(self, thread_id: ThreadId, count: int) -> list[ThreadMessage]:
        """The last `count` messages of a thread, the newest first."""
        ...

    def pending_messages(self, thread_id: ThreadId) -> list[ThreadMessage]:
        """The messages of the user in a thread that wait for a run."""
        ...

    def user_messages_of_run(self, run_id: RunId) -> list[ThreadMessage]:
        """The messages of the user that a run took: the one that started it and those that
        waited for it."""
        ...

    def user_messages_of_step(self, step_id: UUID) -> list[ThreadMessage]:
        """The messages of the user that a step of a run read."""
        ...


class MessageDeliveries(Protocol):
    """What became of the messages of the user: the run they belong to, and whether a step of it
    read them."""

    def attach_to_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """The messages belong to a run, and what became of them stays."""
        ...

    def mark_started_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """The messages started a run."""
        ...

    def mark_pending(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """The messages wait for a run that is not finished."""
        ...

    def mark_delivered(
        self, message_ids: Collection[MessageId], step_id: UUID | None = None
    ) -> None:
        """A step read the messages; without a step, the messages were read where no step keeps
        them."""
        ...

    def detach_from_run(self, message_ids: Collection[MessageId]) -> None:
        """The messages belong to no run and to no step, before they are handed on."""
        ...

    def mark_undelivered(self, message_ids: Collection[MessageId]) -> None:
        """The run that the messages waited for ended before a step read them."""
        ...

    def mark_pending_undelivered(self, thread_id: ThreadId) -> None:
        """Every message that waits in the thread: its run ended before a step read it."""
        ...

    def take_back_from_step(self, step_id: UUID) -> None:
        """The messages that a step read wait again: the step was lost."""
        ...


class ThreadWrites(Protocol):
    """What a run or a reply adds to a thread, under the lock of the thread."""

    def lock_thread(self, thread_id: ThreadId) -> None:
        """Wait for the other transactions that number something in the thread or end a run of
        it, and keep new ones waiting until the transaction of the caller ends."""
        ...

    def post(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """Add a message at the end of a thread, which is then the time of its latest message."""
        ...

    def record_stage(self, thread_id: ThreadId, stage: ThreadStage) -> None:
        """Keep the stage that the latest run of the thread reached."""
        ...


@dataclass(frozen=True, slots=True)
class ThreadMessageStore:
    """The ports of the messages of the threads over a synchronous session, such as the one of a
    run."""

    reads: ThreadMessageReads
    deliveries: MessageDeliveries
    writes: ThreadWrites


class AsyncThreadMessageReads(Protocol):
    """`ThreadMessageReads` in a request, with the page of a thread besides."""

    async def message(self, message_id: MessageId) -> ThreadMessage | None:
        """See `ThreadMessageReads.message`."""
        ...

    async def page_of_thread(
        self, thread_id: ThreadId, *, cursor: int, limit: int
    ) -> tuple[list[ThreadMessage], int | None]:
        """The messages of a thread from the position `cursor`, and the position of the next page
        when there is one."""
        ...

    async def latest_messages(self, thread_id: ThreadId, count: int) -> list[ThreadMessage]:
        """See `ThreadMessageReads.latest_messages`."""
        ...

    async def pending_messages(self, thread_id: ThreadId) -> list[ThreadMessage]:
        """See `ThreadMessageReads.pending_messages`."""
        ...


class AsyncMessageDeliveries(Protocol):
    """`MessageDeliveries` in a request."""

    async def attach_to_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See `MessageDeliveries.attach_to_run`."""
        ...

    async def mark_started_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See `MessageDeliveries.mark_started_run`."""
        ...

    async def mark_pending(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See `MessageDeliveries.mark_pending`."""
        ...

    async def mark_delivered(
        self, message_ids: Collection[MessageId], step_id: UUID | None = None
    ) -> None:
        """See `MessageDeliveries.mark_delivered`."""
        ...

    async def detach_from_run(self, message_ids: Collection[MessageId]) -> None:
        """See `MessageDeliveries.detach_from_run`."""
        ...

    async def mark_undelivered(self, message_ids: Collection[MessageId]) -> None:
        """See `MessageDeliveries.mark_undelivered`."""
        ...

    async def mark_pending_undelivered(self, thread_id: ThreadId) -> None:
        """See `MessageDeliveries.mark_pending_undelivered`."""
        ...

    async def take_back_from_step(self, step_id: UUID) -> None:
        """See `MessageDeliveries.take_back_from_step`."""
        ...


class AsyncThreadWrites(Protocol):
    """`ThreadWrites` in a request."""

    async def lock_thread(self, thread_id: ThreadId) -> None:
        """See `ThreadWrites.lock_thread`."""
        ...

    async def post(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """See `ThreadWrites.post`."""
        ...

    async def record_stage(self, thread_id: ThreadId, stage: ThreadStage) -> None:
        """See `ThreadWrites.record_stage`."""
        ...


@dataclass(frozen=True, slots=True)
class AsyncThreadMessageStore:
    """The ports of the messages of the threads in a request, with an asynchronous session."""

    reads: AsyncThreadMessageReads
    deliveries: AsyncMessageDeliveries
    writes: AsyncThreadWrites
