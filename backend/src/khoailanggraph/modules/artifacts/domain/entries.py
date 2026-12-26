"""The entries of a project as the rules read them: artifacts, their items, and the links between
items."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType


@dataclass(frozen=True, slots=True)
class ArtifactEntry:
    """An artifact at one version, without its items."""

    id: ArtifactId
    project_id: ProjectId
    kind: ArtifactKind
    title: str
    content: Mapping[str, object]
    summary: str | None = None
    # The item that the artifact is about, such as the persona of an interview.
    subject_id: ItemId | None = None
    version: int = 1
    review_status: ReviewStatus = ReviewStatus.DRAFT


@dataclass(frozen=True, slots=True)
class ItemEntry:
    """An item of an artifact at one version."""

    id: ItemId
    project_id: ProjectId
    artifact_id: ArtifactId
    kind: ItemKind
    key: str
    content: Mapping[str, object]
    parent_id: ItemId | None = None
    # Its place among the items with the same parent, from 1.
    position: int = 1
    version: int = 1
    review_status: ReviewStatus = ReviewStatus.DRAFT


@dataclass(frozen=True, slots=True)
class LinkEntry:
    """A trace link, from the later item to the earlier one."""

    link_type: LinkType
    source_id: ItemId
    target_id: ItemId
    source_quote: str | None = None
    target_quote: str | None = None
    note: str | None = None

    def replaces(self, other: LinkEntry) -> bool:
        """Whether both say the same thing about the same two items: a project keeps one of
        them."""
        return (self.link_type, self.source_id, self.target_id) == (
            other.link_type,
            other.source_id,
            other.target_id,
        )


class EntryLookup(Protocol):
    """Reads the saved entries. A deleted entry is not found."""

    def artifact(self, artifact_id: ArtifactId) -> ArtifactEntry | None:
        """An artifact by its id."""

    def newest_artifact(
        self, project_id: ProjectId, kind: ArtifactKind, subject_id: ItemId | None = None
    ) -> ArtifactEntry | None:
        """The artifact of a kind that was created last, about `subject_id` when it is given."""

    def artifacts_of_kind(
        self, project_id: ProjectId, kind: ArtifactKind
    ) -> Sequence[ArtifactEntry]:
        """The artifacts of a kind in a project, the oldest first."""

    def item(self, item_id: ItemId) -> ItemEntry | None:
        """An item by its id."""

    def items_of(self, artifact_id: ArtifactId) -> Sequence[ItemEntry]:
        """The items of an artifact, in the order of their positions."""

    def item_count(self, artifact_id: ArtifactId) -> int:
        """How many items the artifact ever had, the deleted ones included."""

    def links_from(self, item_id: ItemId) -> Sequence[LinkEntry]:
        """The links whose source is the item."""

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> Sequence[LinkEntry]:
        """All links of a type in a project."""
