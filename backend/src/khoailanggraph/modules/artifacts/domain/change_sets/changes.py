"""The kinds of change that a change set holds, each with what is needed to save it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry, LinkEntry
    from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId


@dataclass(frozen=True, slots=True)
class ArtifactCreated:
    """A new artifact."""

    artifact: ArtifactEntry


@dataclass(frozen=True, slots=True)
class ArtifactChanged:
    """New values for some content fields, or a new summary, of an artifact."""

    artifact_id: ArtifactId
    content: Mapping[str, object] | None = None
    summary: str | None = None


@dataclass(frozen=True, slots=True)
class ArtifactApproved:
    """An artifact and its draft items are approved."""

    artifact_id: ArtifactId


@dataclass(frozen=True, slots=True)
class ItemAdded:
    """A new item."""

    item: ItemEntry


@dataclass(frozen=True, slots=True)
class ItemChanged:
    """New values for some lifecycle fields of an item."""

    item_id: ItemId
    content: Mapping[str, object]
    reason: ChangeReason
    # The version that the new values were written for; without one, any version is right.
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class Placement:
    """Where an item stands: its parent, and its position under it."""

    item_id: ItemId
    parent_id: ItemId | None
    position: int


@dataclass(frozen=True, slots=True)
class ItemMoved:
    """An item stands somewhere else. `placements` has the item and the others that make room."""

    item_id: ItemId
    placements: tuple[Placement, ...]
    reason: ChangeReason
    # The version that the item was read at; without one, any version is right.
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class ItemSuperseded:
    """An item no longer counts: a link says what takes its place, if anything does."""

    item_id: ItemId
    # The version that the item was read at; without one, any version is right.
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class ItemDeleted:
    """An item that nothing takes the place of leaves the lists; its versions stay. It holds the
    item as it was when it was deleted."""

    item: ItemEntry
    # The version that the item was read at; without one, any version is right.
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class LinkAdded:
    """A new link, in place of the one that it repeats, if any."""

    link: LinkEntry


type Change = (
    ArtifactCreated
    | ArtifactChanged
    | ArtifactApproved
    | ItemAdded
    | ItemChanged
    | ItemMoved
    | ItemSuperseded
    | ItemDeleted
    | LinkAdded
)
