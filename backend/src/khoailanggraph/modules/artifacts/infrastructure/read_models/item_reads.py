"""The live artifacts and items of a project as entries, read with the session of a request, for
the modules that build on them, and whether a user may reach them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.application.item_directory import ItemAccess, ItemDirectory
from khoailanggraph.modules.artifacts.infrastructure.outline import entry_title
from khoailanggraph.modules.artifacts.infrastructure.read_models import access
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import (
    artifact_entry,
    item_entry,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class SqlItemDirectory(ItemDirectory, ItemAccess):
    """The live artifacts and items, read through the session of the caller."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def live_artifact(self, artifact_id: ArtifactId) -> ArtifactEntry | None:
        """The artifact; None when it does not exist or was deleted."""
        row = await self._session.get(ArtifactRow, artifact_id)
        return None if row is None or row.deleted_at is not None else artifact_entry(row)

    async def live_item(self, item_id: ItemId) -> ItemEntry | None:
        """The item; None when it does not exist or was deleted."""
        row = await self._session.get(ArtifactItemRow, item_id)
        return None if row is None or row.deleted_at is not None else item_entry(row)

    async def item_live_or_deleted(self, item_id: ItemId) -> ItemEntry | None:
        """The item, deleted or not; None when it never existed."""
        row = await self._session.get(ArtifactItemRow, item_id)
        return None if row is None else item_entry(row)

    async def live_items_of_project(self, project_id: ProjectId) -> list[ItemEntry]:
        """The live items of a project, by key."""
        rows = await self._session.scalars(
            select(ArtifactItemRow)
            .where(ArtifactItemRow.project_id == project_id, ArtifactItemRow.deleted_at.is_(None))
            .order_by(ArtifactItemRow.key)
        )
        return [item_entry(row) for row in rows]

    async def live_item_keys(self, project_id: ProjectId) -> dict[ItemId, str]:
        """The key of each live item of a project, by the id of the item."""
        rows = await self._session.execute(
            select(ArtifactItemRow.id, ArtifactItemRow.key).where(
                ArtifactItemRow.project_id == project_id, ArtifactItemRow.deleted_at.is_(None)
            )
        )
        return {item_id: str(key) for item_id, key in rows}

    def title_of(self, item: ItemEntry) -> str:  # noqa: PLR6301 - the method of a port
        """What the item is called: its title field, else its key."""
        return entry_title(item)

    async def check_item_open(self, item_id: ItemId, user_id: UserId) -> None:
        """Raise not found unless the item, live or deleted, is in a project the user opens."""
        await access.owned_item(self._session, item_id, user_id, deleted=True)

    async def check_artifact_open(self, artifact_id: ArtifactId, user_id: UserId) -> None:
        """Raise not found unless the live artifact is in a project the user opens."""
        await access.owned_artifact(self._session, artifact_id, user_id)


def item_directory(session: AsyncSession) -> ItemDirectory:
    """The live artifacts and items, read through the session of the caller."""
    return SqlItemDirectory(session)


def item_access(session: AsyncSession) -> ItemAccess:
    """Whether a user may reach an item or an artifact, read through the session of the caller."""
    return SqlItemDirectory(session)
