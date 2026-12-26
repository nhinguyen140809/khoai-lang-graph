"""The artifacts and items that a user may reach: those of the projects the user
owns. Another user's row answers like a missing one, so nobody learns which ids exist."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId
    from khoailanggraph.shared.types.user_id import UserId


async def owned_artifact(db: AsyncSession, artifact_id: ArtifactId, user_id: UserId) -> ArtifactRow:
    """The live artifact of a project of the user."""
    row = await db.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    await projects_facade(db).open_project(row.project_id, user_id)
    return row


async def owned_item(
    db: AsyncSession, item_id: ItemId, user_id: UserId, *, deleted: bool = False
) -> ArtifactItemRow:
    """The item of a project of the user; `deleted` also reads a soft-deleted item, at an old
    version."""
    row = await db.get(ArtifactItemRow, item_id)
    if row is None or (row.deleted_at is not None and not deleted):
        raise not_found(messages.ITEM_NOT_FOUND)
    await projects_facade(db).open_project(row.project_id, user_id)
    return row


async def artifact_of(db: AsyncSession, item: ArtifactItemRow, user_id: UserId) -> ArtifactRow:
    """The artifact that holds an item of the user."""
    return await owned_artifact(db, item.artifact_id, user_id)
