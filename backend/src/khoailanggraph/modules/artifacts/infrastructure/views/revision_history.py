"""The history of the revisions of an artifact and of its items, as the revisions read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure.stores.revision_snapshots import (
    artifact_snapshot,
    item_snapshot,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.modules.artifacts.infrastructure.views import schemas
from khoailanggraph.modules.artifacts.infrastructure.views.item_views import origin_view
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId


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
