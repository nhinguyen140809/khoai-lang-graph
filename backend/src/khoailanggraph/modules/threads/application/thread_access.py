"""Which threads a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.threads.application.ports import ProjectAccessCheck
    from khoailanggraph.modules.threads.domain.repositories import ThreadReadRepository
    from khoailanggraph.modules.threads.domain.thread import Thread
    from khoailanggraph.shared.types.aggregate_ids import ThreadId


class ThreadAccess:
    """Finds a thread for a user who may open its project."""

    def __init__(self, threads: ThreadReadRepository, can_open_project: ProjectAccessCheck) -> None:
        self._threads = threads
        self._can_open_project = can_open_project

    async def open_thread(self, thread_id: ThreadId, user_id: UUID) -> Thread:
        """The thread, when it is not deleted and the user may open its project. Any other thread
        raises `not_found` like a missing one, so an id cannot tell that a thread of another user
        exists."""
        thread = await self._threads.by_id(thread_id)
        if (
            thread is None
            or thread.is_deleted()
            or not await self._can_open_project(thread.project_id, user_id)
        ):
            raise not_found(messages.THREAD_NOT_FOUND)
        return thread
