"""The entries of a project as the rules read them: artifacts, their items, and the links between
items."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, NewType, Protocol

from khoailanggraph.domain.statuses import ReviewStatus

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

# The workflow definition lists the values of these.
ArtifactKind = NewType("ArtifactKind", str)
ItemKind = NewType("ItemKind", str)
LinkType = NewType("LinkType", str)


@dataclass(frozen=True, slots=True)
class ArtifactEntry:
    """An artifact at one version, without its items."""

    id: str
    project_id: str
    kind: ArtifactKind
    title: str
    content: Mapping[str, object]
    summary: str | None = None
    # The item that the artifact is about, such as the persona of an interview.
    subject_id: str | None = None
    version: int = 1
    review_status: ReviewStatus = ReviewStatus.DRAFT


@dataclass(frozen=True, slots=True)
class ItemEntry:
    """An item of an artifact at one version."""

    id: str
    project_id: str
    artifact_id: str
    kind: ItemKind
    key: str
    content: Mapping[str, object]
    parent_id: str | None = None
    version: int = 1
    review_status: ReviewStatus = ReviewStatus.DRAFT


@dataclass(frozen=True, slots=True)
class LinkEntry:
    """A trace link, from the later item to the earlier one."""

    link_type: LinkType
    source_id: str
    target_id: str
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

    def artifact(self, artifact_id: str) -> ArtifactEntry | None:
        """An artifact by its id."""

    def newest_artifact(
        self, project_id: str, kind: ArtifactKind, subject_id: str | None = None
    ) -> ArtifactEntry | None:
        """The artifact of a kind that was created last, about `subject_id` when it is given."""

    def item(self, item_id: str) -> ItemEntry | None:
        """An item by its id."""

    def items_of(self, artifact_id: str) -> Sequence[ItemEntry]:
        """The items of an artifact, in the order of their positions."""

    def item_count(self, artifact_id: str) -> int:
        """How many items the artifact ever had, the deleted ones included."""

    def links_from(self, item_id: str) -> Sequence[LinkEntry]:
        """The links whose source is the item."""

    def links_of_type(self, project_id: str, link_type: LinkType) -> Sequence[LinkEntry]:
        """All links of a type in a project."""


class KeyNumbers(Protocol):
    """Gives the running numbers of the item keys."""

    def next_number(self, project_id: str, prefix: str) -> int:
        """The next number of a prefix in a project; a number is given once."""
