"""The changes of the messages and the threads that the runs and the assistant make, over the
repositories of a synchronous session: the delivery of the messages of the users, and the new
messages and the stage of a thread."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.application.message_store import MessageDeliveries, ThreadWrites

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable
    from uuid import UUID

    from khoailanggraph.modules.threads.domain.message import (
        MessageId,
        NewMessage,
        ThreadMessage,
    )
    from khoailanggraph.modules.threads.domain.repositories import (
        ThreadActivityRepository,
        UserMessageRepository,
    )
    from khoailanggraph.modules.threads.domain.thread import ThreadStage
    from khoailanggraph.modules.threads.domain.thread_user_message import ThreadUserMessage
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId
    from khoailanggraph.shared.types.clock import Clock


class UserMessageDeliveries(MessageDeliveries):
    """Changes what became of the messages of the users, each through the message, which refuses
    a change that its delivery does not allow."""

    def __init__(self, messages: UserMessageRepository) -> None:
        self._messages = messages

    def attach_to_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        self._change(self._messages.of_ids(message_ids), lambda message: message.join_run(run_id))

    def mark_started_run(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        self._change(self._messages.of_ids(message_ids), lambda message: message.start_run(run_id))

    def mark_pending(self, message_ids: Collection[MessageId], run_id: RunId) -> None:
        """See the port."""
        self._change(
            self._messages.of_ids(message_ids), lambda message: message.wait_for_run(run_id)
        )

    def mark_delivered(
        self, message_ids: Collection[MessageId], step_id: UUID | None = None
    ) -> None:
        """See the port."""
        self._change(self._messages.of_ids(message_ids), lambda message: message.deliver(step_id))

    def detach_from_run(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        self._change(self._messages.of_ids(message_ids), lambda message: message.leave_run())

    def mark_undelivered(self, message_ids: Collection[MessageId]) -> None:
        """See the port."""
        self._change(self._messages.of_ids(message_ids), lambda message: message.give_up())

    def mark_pending_undelivered(self, thread_id: ThreadId) -> None:
        """See the port."""
        self._change(self._messages.pending_in_thread(thread_id), lambda message: message.give_up())

    def take_back_from_step(self, step_id: UUID) -> None:
        """See the port."""
        self._change(self._messages.read_in_step(step_id), lambda message: message.take_back())

    def _change(
        self,
        messages: Iterable[ThreadUserMessage],
        change: Callable[[ThreadUserMessage], None],
    ) -> None:
        for message in messages:
            change(message)
            self._messages.save(message)


class ThreadActivityWrites(ThreadWrites):
    """Adds the messages of a thread and keeps the stage that its latest run reached, each through
    the thread."""

    def __init__(self, threads: ThreadActivityRepository, *, clock: Clock) -> None:
        self._threads = threads
        self._clock = clock

    def lock_thread(self, thread_id: ThreadId) -> None:
        """See the port."""
        self._threads.lock(thread_id)

    def post(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """See the port."""
        self._threads.lock(thread_id)
        posted = self._threads.add_message(thread_id, message)
        thread = self._threads.by_id(thread_id)
        if thread is not None:
            thread.note_message(self._clock())
            self._threads.save_activity(thread)
        return posted

    def record_stage(self, thread_id: ThreadId, stage: ThreadStage) -> None:
        """See the port."""
        thread = self._threads.by_id(thread_id)
        if thread is not None:
            thread.move_to_stage(stage)
            self._threads.save_activity(thread)
