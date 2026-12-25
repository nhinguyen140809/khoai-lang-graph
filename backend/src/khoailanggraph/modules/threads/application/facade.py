"""What other modules may ask of the threads. Every operation delegates to a use case, and a thread
leaves as a `ThreadSnapshot`, so that the other modules depend on what the threads publish, not on
their model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.threads.application.thread_access import ThreadAccess
    from khoailanggraph.modules.threads.domain.thread import Thread
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, ThreadId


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

    async def open_thread(self, thread_id: ThreadId, user_id: UUID) -> ThreadSnapshot:
        """The thread, when it is not deleted and the user may open its project; `not_found`
        otherwise."""
        return ThreadSnapshot.of(await self._access.open_thread(thread_id, user_id))
