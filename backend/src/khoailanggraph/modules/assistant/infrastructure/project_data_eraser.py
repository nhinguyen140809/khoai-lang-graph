"""The data of the assistant that belongs to a project."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete

from khoailanggraph.modules.assistant.infrastructure.tables import HandedOnMessageRow
from khoailanggraph.modules.projects import ProjectDataEraser

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class AssistantProjectDataEraser(ProjectDataEraser):
    """Deletes what the assistant handed on from the threads of a project."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, project_id: ProjectId) -> None:
        """See the port."""
        await self._db.execute(
            delete(HandedOnMessageRow).where(HandedOnMessageRow.project_id == project_id)
        )
