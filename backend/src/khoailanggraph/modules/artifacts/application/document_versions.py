"""The versions written in the documents of a project from outside the agents: a restore of an old
version, of an artifact with its items or of one item, a deletion of an item, and the undo of
what some steps of a run wrote.

A restore makes the old version current again as a new version with the change reason `restored`,
and a deletion gives the entry a new version with the change reason `deleted`, so that nothing is
lost. A change of the user starts from the version that the user read (`If-Match`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.artifacts.application.user_changes import check_read_version
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import VersionedEntryKind
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from uuid import UUID

    from khoailanggraph.modules.artifacts.application.ports import DocumentVersionStore
    from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import (
        VersionedArtifact,
        VersionedItem,
    )
    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.types.clock import Clock


class DocumentVersionUnit(Protocol):
    """Runs a synchronous change of the documents inside the transaction of the caller."""

    async def write[T](self, work: Callable[[DocumentVersionStore], T]) -> T:
        """Run `work` over the store of the documents and return what it returns."""
        ...


class DocumentVersions:
    """The restores and the deletions of the documents of a project, over one store."""

    def __init__(self, store: DocumentVersionStore, *, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    def restore_artifact(
        self, artifact_id: ArtifactId, version: int, *, if_match: str, by: Origin
    ) -> None:
        """Make an old version of an artifact and of its items current again, as new versions, from
        the version that the user read."""
        check_read_version(
            VersionedEntryKind.ARTIFACT, self._live_artifact(artifact_id).version, if_match
        )
        self.put_artifact_back(artifact_id, version, by)

    def put_artifact_back(self, artifact_id: ArtifactId, version: int, by: Origin) -> None:
        """Make an old version of an artifact and of its items current again, as new versions: an
        item of that version comes back as it was then, and a live item that it did not have is
        deleted."""
        artifact = self._live_artifact(artifact_id)
        then = self._store.artifact_version(artifact_id, version)
        if then is None:
            raise not_found(messages.VERSION_NOT_FOUND)
        now = self._clock()
        artifact.bring_back(then)
        parent_ids = set(then.item_versions)
        for item in self._store.items_of(artifact_id):
            if item.id in then.item_versions:
                item_then = self._store.item_version(item.id, then.item_versions[item.id])
                if item_then is None:
                    continue
                item.bring_back(item_then, parent_ids)
                self._store.save_item(item, ChangeReason.RESTORED, by, now)
            elif not item.is_deleted():
                item.delete(now, ())
                self._store.save_item(item, ChangeReason.DELETED, by, now)
        self._store.save_artifact(artifact, ChangeReason.RESTORED, by, now)

    def delete_item(self, item_id: ItemId, *, if_match: str, by: Origin) -> None:
        """Hide an item from the version that the user read: it gets a new version with the reason
        `deleted` and leaves the lists. A section that still holds items is refused."""
        item = self._item(item_id)
        item.check_not_deleted(messages.ITEM_NOT_FOUND)
        check_read_version(VersionedEntryKind.ITEM, item.version, if_match)
        artifact = self._live_artifact(item.artifact_id)
        now = self._clock()
        item.delete(now, self._live_items(item.artifact_id))
        self._store.save_item(item, ChangeReason.DELETED, by, now)
        self._store.save_artifact(artifact, ChangeReason.DELETED, by, now)

    def restore_item(self, item_id: ItemId, version: int, *, if_match: str, by: Origin) -> None:
        """Make an old version of an item current again, as a new version, from the version that
        the user read; it also brings back an item that was deleted."""
        item = self._item(item_id)
        check_read_version(VersionedEntryKind.ITEM, item.version, if_match)
        artifact = self._live_artifact(item.artifact_id)
        then = self._store.item_version(item_id, version)
        if then is None:
            raise not_found(messages.VERSION_NOT_FOUND)
        now = self._clock()
        item.bring_back(then, {live.id for live in self._live_items(item.artifact_id)})
        self._store.save_item(item, ChangeReason.RESTORED, by, now)
        self._store.save_artifact(artifact, ChangeReason.RESTORED, by, now)

    def restore_before_steps(
        self, project_id: ProjectId, step_ids: Collection[UUID], by: Origin
    ) -> None:
        """Set the documents of the project back to how they were before the steps `step_ids` ran.

        Each live artifact goes back to the last version that none of the steps wrote, which also
        removes the items that the steps added, and each artifact that one of the steps created is
        deleted with its items.
        """
        for artifact in self._store.live_artifacts_of(project_id):
            if artifact.created_step_id in step_ids:
                self._delete_with_items(artifact, by)
                continue
            target = next(
                (
                    stored
                    for stored in self._store.artifact_versions(artifact.id)
                    if stored.changed_step_id not in step_ids
                ),
                None,
            )
            if target is not None and target.version != artifact.version:
                self.put_artifact_back(artifact.id, target.version, by)

    def _delete_with_items(self, artifact: VersionedArtifact, by: Origin) -> None:
        now = self._clock()
        for item in self._live_items(artifact.id):
            item.delete(now, ())
            self._store.save_item(item, ChangeReason.DELETED, by, now)
        artifact.delete(now)
        self._store.save_artifact(artifact, ChangeReason.DELETED, by, now)

    def _live_artifact(self, artifact_id: ArtifactId) -> VersionedArtifact:
        artifact = self._store.artifact(artifact_id)
        if artifact is None:
            raise not_found(messages.ARTIFACT_NOT_FOUND)
        artifact.check_not_deleted(messages.ARTIFACT_NOT_FOUND)
        return artifact

    def _item(self, item_id: ItemId) -> VersionedItem:
        """The item, deleted or not; `not_found` when it does not exist."""
        item = self._store.item(item_id)
        if item is None:
            raise not_found(messages.ITEM_NOT_FOUND)
        return item

    def _live_items(self, artifact_id: ArtifactId) -> list[VersionedItem]:
        return [item for item in self._store.items_of(artifact_id) if not item.is_deleted()]
