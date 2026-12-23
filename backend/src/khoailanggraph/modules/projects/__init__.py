"""The projects of a user, and the lookup of one that the other features share."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.projects.dependencies import OwnedProject, OwnsProject

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.projects.models import ProjectRow


async def get_project_row(session: AsyncSession, project_id: UUID, owner_id: UUID) -> ProjectRow:
    """The project of this owner; a project of another user answers like a missing one."""
    # Imported here: the projects service reads the artifacts, which ask for the project of a row.
    from khoailanggraph.features.projects.service import get_project_row as owned  # noqa: PLC0415

    return await owned(session, project_id, owner_id)


__all__ = ["OwnedProject", "OwnsProject", "get_project_row"]
