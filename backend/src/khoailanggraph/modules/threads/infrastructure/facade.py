"""The facade of the threads over the database session of the caller, so that its reads join the
transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.threads.application.facade import ThreadsFacade
from khoailanggraph.modules.threads.application.thread_access import ThreadAccess
from khoailanggraph.modules.threads.infrastructure.repositories import SqlThreadRepository

if TYPE_CHECKING:
    from khoailanggraph.shared.database.session_types import AsyncSession


def threads_facade(db: AsyncSession) -> ThreadsFacade:
    """The facade of the threads that reads with the session `db`."""
    access = ThreadAccess(SqlThreadRepository(db), projects_facade(db).is_open_to)
    return ThreadsFacade(access)
