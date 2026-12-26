"""What other modules may ask of the threads. Every operation delegates to a use case, and a thread
leaves as a `ThreadSnapshot`, so that the other modules depend on what the threads publish, not on
their model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.threads.application.thread_access import ThreadAccess
    from khoailanggraph.modules.threads.domain.thread import Thread
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadSnapshot:
    """What another module may know of a thread that a user may open."""

    id: ThreadId
    project_id: ProjectId

    @classmethod
    def of(cls, thread: Thread) -> ThreadSnapshot:
        """The snapshot of a thread."""
        return cls(id=thread.id, project_id=thread.project_id)


class ThreadsFacade:
    """The public API of the threads: which threads a user may open."""

    def __init__(self, access: ThreadAccess) -> None:
        self._access = access

    async def open_thread(self, thread_id: ThreadId, user_id: UserId) -> ThreadSnapshot:
        """The thread, when it is not deleted and the user may open its project; `not_found`
        otherwise."""
        return ThreadSnapshot.of(await self._access.open_thread(thread_id, user_id))

    async def thread_of_any_owner(self, thread_id: ThreadId) -> ThreadSnapshot | None:
        """The thread with this id, deleted or not and whoever may open it, for the work that a
        run or a reply already started in it; None when there is none."""
        thread = await self._access.thread_of_any_owner(thread_id)
        return None if thread is None else ThreadSnapshot.of(thread)
