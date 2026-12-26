"""An artifact and an item as a restore or a deletion changes them, and what a stored version of
each keeps.

A restore makes an old version current again and a deletion hides an entry; neither removes
anything, since every version of an entry is kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.shared.entities.soft_deletion import SoftDeletable
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId


class VersionedEntryKind(StrEnum):
    """The kind of an entry that a version names: an artifact or one of its items."""

    ARTIFACT = "artifact"
    ITEM = "item"


@dataclass(frozen=True, slots=True, kw_only=True)
class ItemVersionContent:
    """What a stored version of an item keeps. A version stored before a field was kept has
    None for it."""

    content: Mapping[str, object]
    position: int | None
    parent_id: ItemId | None
    review_status: ReviewStatus | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactVersionContent:
    """What a stored version of an artifact keeps, with the version of each of its items then.
    A version stored before a field was kept has None for it."""

    title: str | None
    summary: str | None
    content: Mapping[str, object]
    review_status: ReviewStatus | None
    item_versions: Mapping[ItemId, int]


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredArtifactVersion:
    """One stored version of an artifact, and the step that wrote it, if a step did."""

    version: int
    changed_step_id: UUID | None


@dataclass(slots=True, kw_only=True)
class VersionedItem(SoftDeletable):
    """An item at its current version, which a restore or a deletion changes."""

    id: ItemId
    artifact_id: ArtifactId
    content: Mapping[str, object]
    position: int
    parent_id: ItemId | None
    review_status: ReviewStatus
    version: int
    deleted_at: datetime | None = None

    def delete(self, now: datetime, live_items: Collection[VersionedItem]) -> None:
        """Hide the item; a deleted item reads like a missing one, and a section that still holds
        live items is refused with `invalid_state`."""
        self.check_not_deleted(messages.ITEM_NOT_FOUND)
        if any(item.parent_id == self.id for item in live_items):
            raise invalid_state(messages.ITEM_HOLDS_ITEMS)
        self.deleted_at = now

    def bring_back(self, then: ItemVersionContent, live_parent_ids: Collection[ItemId]) -> None:
        """Make the item what an old version of it was, live again. Its parent stays only when it
        is live now; otherwise the item goes to the top level."""
        self.deleted_at = None
        self.content = then.content
        if then.position is not None:
            self.position = then.position
        self.parent_id = then.parent_id if then.parent_id in live_parent_ids else None
        if then.review_status is not None:
            self.review_status = then.review_status


@dataclass(slots=True, kw_only=True)
class VersionedArtifact(SoftDeletable):
    """An artifact at its current version, without its items, which a restore or a deletion
    changes."""

    id: ArtifactId
    project_id: ProjectId
    title: str
    summary: str | None
    content: Mapping[str, object]
    review_status: ReviewStatus
    version: int
    # The step that created the artifact, if a step did.
    created_step_id: UUID | None
    deleted_at: datetime | None = None

    def delete(self, now: datetime) -> None:
        """Hide the artifact; a deleted artifact reads like a missing one."""
        self.check_not_deleted(messages.ARTIFACT_NOT_FOUND)
        self.deleted_at = now

    def bring_back(self, then: ArtifactVersionContent) -> None:
        """Make the artifact what an old version of it was, without its items; a deleted artifact
        reads like a missing one."""
        self.check_not_deleted(messages.ARTIFACT_NOT_FOUND)
        if then.title is not None:
            self.title = then.title
        self.summary = then.summary
        self.content = then.content
        if then.review_status is not None:
            self.review_status = then.review_status
