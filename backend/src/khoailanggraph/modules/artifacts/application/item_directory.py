"""What the artifacts give the modules that build on their items: the live artifacts and items as
entries, and whether a user may reach them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class ItemDirectory(Protocol):
    """The live artifacts and items of the projects, as entries."""

    async def live_item(self, item_id: ItemId) -> ItemEntry | None:
        """The item; None when it does not exist or was deleted."""
        ...

    async def item_live_or_deleted(self, item_id: ItemId) -> ItemEntry | None:
        """The item, deleted or not; None when it never existed."""
        ...

    async def live_artifact(self, artifact_id: ArtifactId) -> ArtifactEntry | None:
        """The artifact; None when it does not exist or was deleted."""
        ...

    async def live_items_of_project(self, project_id: ProjectId) -> list[ItemEntry]:
        """The live items of a project, by key."""
        ...

    async def live_item_keys(self, project_id: ProjectId) -> dict[ItemId, str]:
        """The key of each live item of a project, by the id of the item."""
        ...

    def title_of(self, item: ItemEntry) -> str:
        """What the item is called."""
        ...


class ItemAccess(Protocol):
    """Whether a user may reach an item or an artifact: it is in a project the user opens."""

    async def check_item_open(self, item_id: ItemId, user_id: UserId) -> None:
        """Raise not found unless the item, live or deleted, is in a project the user opens."""
        ...

    async def check_artifact_open(self, artifact_id: ArtifactId, user_id: UserId) -> None:
        """Raise not found unless the live artifact is in a project the user opens."""
        ...
