"""The threads of a project, with their messages."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.projects import ProjectDataEraser
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ThreadsProjectDataEraser(ProjectDataEraser):
    """Deletes the threads of a project and their messages."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        thread_ids = select(ThreadRow.id).where(ThreadRow.project_id == project_id)
        await self._db.execute(delete(MessageRow).where(MessageRow.thread_id.in_(thread_ids)))
        await self._db.execute(delete(ThreadRow).where(ThreadRow.project_id == project_id))
