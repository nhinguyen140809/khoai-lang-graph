"""The live documents and items of one project as entries, found by kind, by key, by id or by when
they last changed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


@dataclass(frozen=True, slots=True)
class OutlinedItem:
    """An item of a document with its number in the outline of the document, such as `2.1`."""

    outline_number: str
    item: ItemEntry


class ProjectArtifactReads(Protocol):
    """The live documents and items of a project. A deleted one is never found."""

    async def newest_artifact_of_kind(
        self, project_id: ProjectId, kind: ArtifactKind
    ) -> ArtifactEntry | None:
        """The document of `kind` that was created last: the one a person means by its kind."""
        ...

    async def artifact_in_project(
        self, project_id: ProjectId, artifact_id: ArtifactId
    ) -> ArtifactEntry | None:
        """The document with this id, only when it belongs to the project."""
        ...

    async def artifacts_of_project(
        self, project_id: ProjectId, *, limit: int
    ) -> list[ArtifactEntry]:
        """The first `limit` documents of the project, the oldest first."""
        ...

    async def outline_page(
        self, artifact_id: ArtifactId, *, cursor: int, limit: int
    ) -> tuple[list[OutlinedItem], int | None]:
        """The items of a document in outline order from the position `cursor`, and the position
        of the next page when there is one."""
        ...

    async def item_by_key(self, project_id: ProjectId, key: str) -> ItemEntry | None:
        """The item of the project with this key; of two, the one that changed last."""
        ...

    async def item_in_project(self, project_id: ProjectId, item_id: ItemId) -> ItemEntry | None:
        """The item with this id, only when it belongs to the project."""
        ...

    async def recently_changed_items(
        self, project_id: ProjectId, *, limit: int, kinds: Collection[ItemKind] | None = None
    ) -> list[ItemEntry]:
        """The items of the project that changed last, the latest first, of `kinds` when it is
        given."""
        ...

    async def item_counts_by_kind(self, project_id: ProjectId) -> dict[ItemKind, int]:
        """How many items of each kind the project holds; a kind without items is missing."""
        ...
