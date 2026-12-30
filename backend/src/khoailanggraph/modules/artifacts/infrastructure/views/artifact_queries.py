"""The documents of a project as the client reads them, and the revisions of each change."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.domain.item_search import ItemSearchQuery, searchable_text_of
from khoailanggraph.modules.artifacts.infrastructure.keyword_item_ranker import KeywordItemRanker
from khoailanggraph.modules.artifacts.infrastructure.outline import (
    numbering_of,
    outline_in_order,
    outline_of,
)
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import item_entry
from khoailanggraph.modules.artifacts.infrastructure.stores.revision_snapshots import item_versions
from khoailanggraph.modules.artifacts.infrastructure.stores.revisions import (
    artifact_revision_at,
    changed_columns,
    copy_row,
    item_at_revision,
    item_revision_at,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.modules.artifacts.infrastructure.views.item_views import (
    artifact_view,
    item_view,
    outline_item_view,
)
from khoailanggraph.shared.database.json_bytes import json_bytes, read_list, read_object
from khoailanggraph.shared.database.paging import fetch_page, page_of
from khoailanggraph.shared.ids.random_ids import UUID
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
    from khoailanggraph.modules.artifacts.infrastructure.views import schemas
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId, RunId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


async def search_project_items(  # noqa: PLR0913 - older than the rule
    session: AsyncSession,
    project_id: ProjectId,
    *,
    query: str,
    kind: ItemKind | None = None,
    review_status: ReviewStatus | None = None,
    run_id: RunId | None = None,
    limit: int,
    cursor: int,
) -> tuple[list[schemas.Item], int | None]:
    """The items of a project, filtered by kind, review status and run (the items that run
    created or changed); ordered by key, or by how well they match when a text is given; cursor
    pagination."""
    conditions = [
        ArtifactItemRow.project_id == project_id,
        ArtifactItemRow.deleted_at.is_(None),
    ]
    if kind is not None:
        conditions.append(ArtifactItemRow.kind == kind)
    if review_status is not None:
        conditions.append(ArtifactItemRow.review_status == review_status)
    if run_id is not None:
        conditions.append(
            ArtifactItemRow.id.in_(
                select(ItemRevisionRow.item_id).where(ItemRevisionRow.changed_run_id == run_id)
            )
        )
    rows = list(
        (
            await session.scalars(
                select(ArtifactItemRow).where(*conditions).order_by(ArtifactItemRow.key)
            )
        ).all()
    )
    if query.strip():
        rows = _ranked_rows(rows, query)
    numbering = await numbering_of(session, {row.artifact_id for row in rows})
    views = [item_view(row, numbering) for row in rows]
    return page_of(views, cursor=cursor, limit=limit)


def _ranked_rows(rows: list[ArtifactItemRow], query: str) -> list[ArtifactItemRow]:
    """The rows that hold the words of the query, the best match first; rows that match as well
    keep their order."""
    by_id = {row.id: row for row in rows}
    ranked = KeywordItemRanker().rank(
        [searchable_text_of(item_entry(row)) for row in rows],
        ItemSearchQuery(text=query),
        max_excerpt_chars=None,
    )
    return [by_id[match.item_id] for match in ranked]


async def list_project_artifacts(  # noqa: PLR0913 - older than the rule
    session: AsyncSession,
    project_id: ProjectId,
    *,
    kind: ArtifactKind | None = None,
    review_status: ReviewStatus | None = None,
    limit: int,
    cursor: int,
) -> tuple[list[schemas.Artifact], int | None]:
    """The artifacts of a project, in creation order, filtered by kind and review status."""
    conditions = [ArtifactRow.project_id == project_id, ArtifactRow.deleted_at.is_(None)]
    if kind is not None:
        conditions.append(ArtifactRow.kind == kind)
    if review_status is not None:
        conditions.append(ArtifactRow.review_status == review_status)
    statement = (
        select(ArtifactRow).where(*conditions).order_by(ArtifactRow.created_at, ArtifactRow.id)
    )
    rows, next_cursor = await fetch_page(session, statement, cursor=cursor, limit=limit)
    counts = dict(
        (
            await session.execute(
                select(ArtifactItemRow.artifact_id, func.count())
                .where(
                    ArtifactItemRow.project_id == project_id,
                    ArtifactItemRow.deleted_at.is_(None),
                )
                .group_by(ArtifactItemRow.artifact_id)
            )
        )
        .tuples()
        .all()
    )
    views = [artifact_view(row, int(counts.get(row.id, 0))) for row in rows]
    return views, next_cursor


async def list_artifact_items(  # noqa: PLR0913 - older than the rule
    session: AsyncSession,
    artifact_id: ArtifactId,
    *,
    kind: ItemKind | None,
    review_status: ReviewStatus | None,
    parent_item_id: UUID | None,
    version: int | None = None,
    limit: int,
    cursor: int,
) -> tuple[list[schemas.OutlineItem], int | None]:
    """The live items of one artifact in outline order (a section, then what it contains);
    with `version`, the items as they were at that version of the artifact.

    The outline numbers come from the whole artifact; a filter only keeps some of its items.
    """
    if version is None:
        rows = list(
            (
                await session.scalars(
                    select(ArtifactItemRow).where(
                        ArtifactItemRow.artifact_id == artifact_id,
                        ArtifactItemRow.deleted_at.is_(None),
                    )
                )
            ).all()
        )
    else:
        revision = await artifact_revision_at(session, artifact_id, version)
        rows = []
        for entry in item_versions(revision.item_versions_json):
            item = await session.get(ArtifactItemRow, UUID(entry["item_id"]))
            if item is not None:
                item_revision = await item_revision_at(session, item.id, entry["version"])
                rows.append(item_at_revision(item, item_revision))
    numbering = outline_of(rows)
    kept = [
        row
        for row in outline_in_order(rows)
        if (kind is None or row.kind == kind)
        and (review_status is None or row.review_status == review_status)
        and (parent_item_id is None or row.parent_item_id == parent_item_id)
    ]
    views = [outline_item_view(row, numbering) for row in kept]
    return page_of(views, cursor=cursor, limit=limit)


async def get_item(
    session: AsyncSession, item_id: ItemId, version: int | None = None
) -> schemas.Item:
    """One item; with `version`, the item as it was then. Without it, an item that was deleted
    answers 404."""
    row = await session.get(ArtifactItemRow, item_id)
    if row is None or (version is None and row.deleted_at is not None):
        raise not_found(messages.ITEM_NOT_FOUND)
    numbering = await numbering_of(session, {row.artifact_id})
    if version is not None:
        row = item_at_revision(row, await item_revision_at(session, item_id, version))
    return item_view(row, numbering)


async def get_artifact(
    session: AsyncSession, artifact_id: ArtifactId, version: int | None = None
) -> schemas.Artifact:
    """One artifact; with `version`, the artifact as it was then. Without it, an artifact that
    was deleted answers 404."""
    row = await session.get(ArtifactRow, artifact_id)
    if row is None or (version is None and row.deleted_at is not None):
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    if version is None:
        count = await session.scalar(
            select(func.count()).where(
                ArtifactItemRow.artifact_id == artifact_id, ArtifactItemRow.deleted_at.is_(None)
            )
        )
        return artifact_view(row, int(count or 0))
    revision = await artifact_revision_at(session, artifact_id, version)
    snapshot = read_object(revision.snapshot_json)
    then = copy_row(
        row,
        title=snapshot.get("title", row.title),
        summary=snapshot.get("summary"),
        content_json=json_bytes(snapshot.get("content", {})),
        review_status=snapshot.get("review_status", row.review_status),
        version=revision.version,
        updated_at=revision.created_at,
        **changed_columns("updated", revision),
    )
    return artifact_view(then, len(read_list(revision.item_versions_json)))
