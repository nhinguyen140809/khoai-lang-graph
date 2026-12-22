"""The artifacts and items that a user may reach: those of the projects the user
owns. Another user's row answers like a missing one, so nobody learns which ids exist."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.features.artifacts import messages
from khoailanggraph.features.artifacts.models import ArtifactItemRow, ArtifactRow
from khoailanggraph.features.projects import get_project_row
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.me import UserRow


async def owned_artifact(db: AsyncSession, artifact_id: UUID, user: UserRow) -> ArtifactRow:
    """The live artifact of a project of the user."""
    row = await db.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    await get_project_row(db, row.project_id, UUID(str(user.id)))
    return row


async def owned_item(
    db: AsyncSession, item_id: UUID, user: UserRow, *, deleted: bool = False
) -> ArtifactItemRow:
    """The item of a project of the user; `deleted` also reads a soft-deleted item, at an old
    version."""
    row = await db.get(ArtifactItemRow, item_id)
    if row is None or (row.deleted_at is not None and not deleted):
        raise not_found(messages.ITEM_NOT_FOUND)
    await get_project_row(db, row.project_id, UUID(str(user.id)))
    return row


async def artifact_of(db: AsyncSession, item: ArtifactItemRow, user: UserRow) -> ArtifactRow:
    """The artifact that holds an item of the user."""
    return await owned_artifact(db, item.artifact_id, user)
