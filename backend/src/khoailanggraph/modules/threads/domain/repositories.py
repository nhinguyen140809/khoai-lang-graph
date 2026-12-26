"""What the threads need to keep and find their threads; the infrastructure implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from khoailanggraph.modules.threads.domain.message import MessageId, NewMessage, ThreadMessage
    from khoailanggraph.modules.threads.domain.thread import Thread, ThreadPage
    from khoailanggraph.modules.threads.domain.thread_user_message import ThreadUserMessage
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, ThreadId


class ThreadReadRepository(Protocol):
    """The threads as they are read, in the transaction of the caller."""

    async def by_id(self, thread_id: ThreadId) -> Thread | None:
        """The thread with this id, deleted or not; None when there is none."""
        ...

    async def page_of_projects(
        self, project_ids: Collection[ProjectId], *, cursor: int, limit: int
    ) -> ThreadPage:
        """The live threads of some projects, the latest message first, from the position
        `cursor`."""
        ...


class ThreadWriteRepository(Protocol):
    """The threads as they are changed, in the transaction of the caller."""

    async def add(self, thread: Thread) -> None:
        """Keep a new thread."""
        ...

    async def save(self, thread: Thread) -> None:
        """Keep the changes of a thread."""
        ...

    async def lock(self, thread_id: ThreadId) -> None:
        """Wait for the other transactions that number something in the thread or end a run of it,
        and keep new ones waiting until the transaction of the caller ends."""
        ...


# The repositories below are synchronous: a run walks with a synchronous session, and a request
# runs them over the synchronous side of its own session.


class ThreadActivityRepository(Protocol):
    """What a run or a reply adds to the threads: the messages, the time of the latest one and the
    stage that the latest run reached, in the transaction of the caller."""

    def lock(self, thread_id: ThreadId) -> None:
        """Wait for the other transactions that number something in the thread or end a run of it,
        and keep new ones waiting until the transaction of the caller ends."""
        ...

    def by_id(self, thread_id: ThreadId) -> Thread | None:
        """The thread with this id, deleted or not; None when there is none."""
        ...

    def save_activity(self, thread: Thread) -> None:
        """Keep the time of the latest message and the stage of a thread, and nothing else of it."""
        ...

    def add_message(self, thread_id: ThreadId, message: NewMessage) -> ThreadMessage:
        """Keep a message at the end of a thread, numbered after the last one."""
        ...


class UserMessageRepository(Protocol):
    """The messages of the users, as their delivery changes, in the transaction of the caller.
    Every list is in the order the messages were sent; an id of no message of a user is left
    out."""

    def of_ids(self, message_ids: Collection[MessageId]) -> list[ThreadUserMessage]:
        """The messages of the users with these ids."""
        ...

    def pending_in_thread(self, thread_id: ThreadId) -> list[ThreadUserMessage]:
        """The messages of the users in a thread that wait for a run."""
        ...

    def read_in_step(self, step_id: UUID) -> list[ThreadUserMessage]:
        """The messages of the users that a step of a run read."""
        ...

    def save(self, message: ThreadUserMessage) -> None:
        """Keep what became of the message."""
        ...
