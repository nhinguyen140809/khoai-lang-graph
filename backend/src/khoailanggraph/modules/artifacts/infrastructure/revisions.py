"""The revisions of the artifacts and their items: written with each change, read as the history
of a document and as the document at one of its versions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure import schemas
from khoailanggraph.modules.artifacts.infrastructure.revision_snapshots import (
    ArtifactSnapshot,
    ItemSnapshot,
    ItemVersion,
    artifact_snapshot,
    item_snapshot,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.modules.artifacts.infrastructure.views import origin_view, outline_in_order
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.kernel.aggregate_ids import parse_item_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId


REVISION_VERSION = 1


def item_revision_row(entry: ArtifactItemRow, reason: ChangeReason, by: Origin) -> ItemRevisionRow:
    """The revision of an item at its current version: what the item was and who changed it."""
    return ItemRevisionRow(
        item_id=entry.id,
        version=entry.version,
        snapshot_json=json_bytes(
            ItemSnapshot(
                content=read_object(entry.content_json),
                position=entry.position,
                parent_item_id=str(entry.parent_item_id) if entry.parent_item_id else None,
                review_status=entry.review_status,
                deleted=entry.deleted_at is not None,
            )
        ),
        change_reason=reason,
        **_changed(by),
    )


def _changed(by: Origin) -> dict[str, object]:
    """The `changed_*` columns of a revision row for an origin."""
    return {
        "changed_actor": by.actor,
        "changed_agent_role": by.agent_role,
        "changed_by_user_id": by.user_id,
        "changed_run_id": by.run_id,
        "changed_step_id": by.step_id,
    }


def write_artifact_revision(
    session: Session, row: ArtifactRow, reason: ChangeReason, by: Origin
) -> ArtifactRevisionRow:
    """The revision of an artifact at its current version: what it was, the versions of its
    items in outline order, and who changed it."""
    item_rows = session.scalars(
        select(ArtifactItemRow).where(
            ArtifactItemRow.artifact_id == row.id, ArtifactItemRow.deleted_at.is_(None)
        )
    ).all()
    item_versions = [
        ItemVersion(item_id=str(item.id), version=item.version)
        for item in outline_in_order(list(item_rows))
    ]
    revision = ArtifactRevisionRow(
        artifact_id=row.id,
        version=row.version,
        snapshot_json=json_bytes(
            ArtifactSnapshot(
                title=row.title,
                summary=row.summary,
                content=read_object(row.content_json),
                review_status=row.review_status,
            )
        ),
        item_versions_json=json_bytes(item_versions),
        change_reason=reason,
        **_changed(by),
    )
    session.add(revision)
    session.flush()
    return revision


def bump_artifact(
    session: Session,
    row: ArtifactRow,
    reason: ChangeReason,
    by: Origin,
    now: datetime | None = None,
) -> None:
    """The artifact or one of its items changed: a new version of the artifact, with its
    revision, changed at `now` or else at the time of the clock."""
    row.version += 1
    origins.write(row, origins.OriginColumns.UPDATED, by)
    row.updated_at = utcnow() if now is None else now
    session.flush()
    write_artifact_revision(session, row, reason, by)


async def item_revisions(session: AsyncSession, item_id: ItemId) -> list[schemas.ItemRevision]:
    """The versions of one item, newest first; they stay readable after the item is deleted."""
    row = await session.get(ArtifactItemRow, item_id)
    if row is None:
        raise not_found(messages.ITEM_NOT_FOUND)
    history = list(
        (
            await session.scalars(
                select(ItemRevisionRow)
                .where(ItemRevisionRow.item_id == item_id)
                .order_by(ItemRevisionRow.version.desc())
            )
        ).all()
    )
    return [
        schemas.ItemRevision(
            version=entry.version,
            change_reason=entry.change_reason,
            changed_by=origin_view(origins.read(entry, origins.OriginColumns.CHANGED)),
            created_at=entry.created_at,
            content=item_snapshot(entry.snapshot_json).get("content", {}),
        )
        for entry in history
    ]


async def artifact_revisions(
    session: AsyncSession, artifact_id: ArtifactId
) -> list[schemas.ArtifactRevision]:
    """The versions of one artifact, newest first, each with the content it had."""
    row = await session.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    history = (
        await session.scalars(
            select(ArtifactRevisionRow)
            .where(ArtifactRevisionRow.artifact_id == artifact_id)
            .order_by(ArtifactRevisionRow.version.desc())
        )
    ).all()
    return [
        schemas.ArtifactRevision(
            version=entry.version,
            change_reason=entry.change_reason,
            changed_by=origin_view(origins.read(entry, origins.OriginColumns.CHANGED)),
            created_at=entry.created_at,
            content=artifact_snapshot(entry.snapshot_json).get("content", {}),
        )
        for entry in history
    ]


def copy_row[RowT: (ArtifactItemRow, ArtifactRow)](row: RowT, **changes: object) -> RowT:
    """A detached copy of a row with some columns replaced: an item or an artifact as it was."""
    columns = {attr.key: getattr(row, attr.key) for attr in row.__mapper__.column_attrs}
    return type(row)(**{**columns, **changes})


def changed_columns(
    prefix: str, revision: ArtifactRevisionRow | ItemRevisionRow
) -> dict[str, object]:
    """The `<prefix>_*` origin columns holding who made a revision."""
    by = origins.read(revision, origins.OriginColumns.CHANGED)
    return {
        f"{prefix}_actor": by.actor,
        f"{prefix}_agent_role": by.agent_role,
        f"{prefix}_by_user_id": by.user_id,
        f"{prefix}_run_id": by.run_id,
        f"{prefix}_step_id": by.step_id,
    }


def item_at_revision(row: ArtifactItemRow, revision: ItemRevisionRow) -> ArtifactItemRow:
    """The item as it was at one of its versions."""
    snapshot = item_snapshot(revision.snapshot_json)
    parent = snapshot.get("parent_item_id")
    return copy_row(
        row,
        content_json=json_bytes(snapshot.get("content", {})),
        position=snapshot.get("position", row.position),
        parent_item_id=parse_item_id(parent) if parent else None,
        review_status=snapshot.get("review_status", row.review_status),
        version=revision.version,
        updated_at=revision.created_at,
        **changed_columns("updated", revision),
    )


async def item_revision_at(session: AsyncSession, item_id: ItemId, version: int) -> ItemRevisionRow:
    """The revision of an item at a version; `404` when the item never had that version."""
    """The revision of an item at a version; `404` when the item never had that version."""
    revision = await session.get(ItemRevisionRow, (item_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    return revision


async def artifact_revision_at(
    session: AsyncSession, artifact_id: ArtifactId, version: int
) -> ArtifactRevisionRow:
    """The revision of an artifact at a version; `404` when it never had that version."""
    """The revision of an artifact at a version; `404` when the artifact never had that version."""
    revision = await session.get(ArtifactRevisionRow, (artifact_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    return revision
