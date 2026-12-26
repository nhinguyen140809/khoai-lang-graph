"""The versions that a user writes in a document: a restore of an old version, of an artifact with
its items or of one item, and a deletion of an item. The user changes a document in no other way:
the agents change it from the inputs of the user.

A restore makes the old version current again as a new version with the change reason `restored`,
and a deletion gives the item a new version with the change reason `deleted`, so that nothing is
lost. Each starts from the version that the user read (`If-Match`), see `user_changes` of the
application.

The functions take a synchronous session and are called with `session.run_sync`, so that a change
goes through the same helpers as the writes of the agents: a new version of the item, its revision,
a new version of the artifact and its revision.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.modules.artifacts.application.user_changes import check_read_version
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.artifacts.infrastructure.revision_snapshots import (
    ItemSnapshot,
    artifact_snapshot,
    item_snapshot,
    item_versions,
)
from khoailanggraph.modules.artifacts.infrastructure.revisions import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.shared.database import origin as origins
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId
from khoailanggraph.shared.types.errors import invalid_state, not_found

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.database.origin import Origin


def _live_artifact(session: Session, artifact_id: ArtifactId) -> ArtifactRow:
    row = session.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    return row


def _item(session: Session, item_id: ItemId, *, deleted: bool = False) -> ArtifactItemRow:
    row = session.get(ArtifactItemRow, item_id)
    if row is None or (row.deleted_at is not None and not deleted):
        raise not_found(messages.ITEM_NOT_FOUND)
    return row


def _live_items(session: Session, artifact_id: ArtifactId) -> list[ArtifactItemRow]:
    return list(
        session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.artifact_id == artifact_id,
                ArtifactItemRow.deleted_at.is_(None),
            )
        ).all()
    )


def _changed_item(row: ArtifactItemRow, reason: ChangeReason, by: Origin, session: Session) -> None:
    """A new version of an item, with its revision."""
    row.version += 1
    origins.write(row, origins.OriginColumns.UPDATED, by)
    row.updated_at = utcnow()
    session.flush()
    session.add(item_revision_row(row, reason, by))
    session.flush()


def _apply_snapshot(
    row: ArtifactItemRow, snapshot: ItemSnapshot, live_parents: set[ItemId]
) -> None:
    """Put an item back to what a revision says: its content, place and review status."""
    row.content_json = json_bytes(snapshot.get("content", {}))
    row.position = snapshot.get("position", row.position)
    parent = snapshot.get("parent_item_id")
    parent_id = ItemId(UUID(parent)) if parent else None
    row.parent_item_id = parent_id if parent_id in live_parents else None
    row.review_status = snapshot.get("review_status", row.review_status)


def restore_artifact(
    session: Session, artifact_id: ArtifactId, version: int, *, if_match: str, by: Origin
) -> ArtifactRow:
    """Make an old version of an artifact and of its items current again, as new versions, from
    the version that the user read."""
    check_read_version("artifact", _live_artifact(session, artifact_id).version, if_match)
    return put_artifact_back(session, artifact_id, version, by)


def put_artifact_back(
    session: Session, artifact_id: ArtifactId, version: int, by: Origin
) -> ArtifactRow:
    """Make an old version of an artifact and of its items current again, as new versions; also
    a retry puts the documents back to where it starts from."""
    row = _live_artifact(session, artifact_id)
    revision = session.get(ArtifactRevisionRow, (artifact_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    snapshot = artifact_snapshot(revision.snapshot_json)
    row.title = snapshot.get("title", row.title)
    row.summary = snapshot.get("summary")
    row.content_json = json_bytes(snapshot.get("content", {}))
    row.review_status = snapshot.get("review_status", row.review_status)
    wanted = {
        ItemId(UUID(entry["item_id"])): entry["version"]
        for entry in item_versions(revision.item_versions_json)
    }
    every = list(
        session.scalars(select(ArtifactItemRow).where(ArtifactItemRow.artifact_id == artifact_id))
    )
    parents = set(wanted)
    for item in every:
        if item.id in wanted:
            then = session.get(ItemRevisionRow, (item.id, wanted[item.id]))
            if then is None:
                continue
            item.deleted_at = None
            _apply_snapshot(item, item_snapshot(then.snapshot_json), parents)
            _changed_item(item, ChangeReason.RESTORED, by, session)
        elif item.deleted_at is None:
            item.deleted_at = utcnow()
            _changed_item(item, ChangeReason.DELETED, by, session)
    bump_artifact(session, row, ChangeReason.RESTORED, by)
    return row


def delete_item(session: Session, item_id: ItemId, *, if_match: str, by: Origin) -> None:
    """Soft delete: the item gets a new version with the reason `deleted` and leaves the lists.
    A section that still holds items is refused."""
    row = _item(session, item_id)
    check_read_version("item", row.version, if_match)
    artifact = _live_artifact(session, row.artifact_id)
    if any(entry.parent_item_id == item_id for entry in _live_items(session, row.artifact_id)):
        raise invalid_state(messages.ITEM_HOLDS_ITEMS)
    row.deleted_at = utcnow()
    _changed_item(row, ChangeReason.DELETED, by, session)
    bump_artifact(session, artifact, ChangeReason.DELETED, by)


def restore_item(
    session: Session, item_id: ItemId, version: int, *, if_match: str, by: Origin
) -> ArtifactItemRow:
    """Make an old version of an item current again, as a new version; it also brings back an
    item that was deleted."""
    row = _item(session, item_id, deleted=True)
    check_read_version("item", row.version, if_match)
    artifact = _live_artifact(session, row.artifact_id)
    revision = session.get(ItemRevisionRow, (item_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    parents = {entry.id for entry in _live_items(session, row.artifact_id)}
    row.deleted_at = None
    _apply_snapshot(row, item_snapshot(revision.snapshot_json), parents)
    _changed_item(row, ChangeReason.RESTORED, by, session)
    bump_artifact(session, artifact, ChangeReason.RESTORED, by)
    return row
