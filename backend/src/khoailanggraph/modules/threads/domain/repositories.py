"""What the threads need to keep and find their threads; the infrastructure implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.modules.threads.domain.thread import Thread, ThreadPage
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
