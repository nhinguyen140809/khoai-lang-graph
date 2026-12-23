"""The facades of the projects over the database session of the caller, so that their reads and
writes join the transaction of the caller, which commits them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.application.facade import ProjectsFacade, SyncProjectsFacade
from khoailanggraph.modules.projects.application.first_run import FirstRunNaming, InitialMessages
from khoailanggraph.modules.projects.application.project_access import ProjectAccess
from khoailanggraph.modules.projects.infrastructure.repositories import (
    SqlProjectRepository,
    SyncSqlProjectRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


def projects_facade(db: AsyncSession) -> ProjectsFacade:
    """The facade of the projects that reads and writes with the session `db`."""
    repository = SqlProjectRepository(db)
    return ProjectsFacade(ProjectAccess(repository), InitialMessages(repository))


def sync_projects_facade(db: Session) -> SyncProjectsFacade:
    """The facade of the projects for a caller that does not await, over the session `db`."""
    return SyncProjectsFacade(FirstRunNaming(SyncSqlProjectRepository(db)))
