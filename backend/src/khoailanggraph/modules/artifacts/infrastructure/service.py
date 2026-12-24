"""The documents of a project as the client reads them, and the revisions of each change."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from khoailanggraph.domain import rules as domain_rules
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure.revisions import (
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
from khoailanggraph.modules.artifacts.infrastructure.views import (
    artifact_view,
    item_view,
    matches,
    numbering_of,
    outline_in_order,
    outline_item_view,
    outline_of,
)
from khoailanggraph.platform.ids import UUID
from khoailanggraph.platform.json_bytes import json_bytes, read_list, read_object
from khoailanggraph.platform.paging import fetch_page, page_of
from khoailanggraph.shared.types.errors import FieldProblem, not_found

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.infrastructure import schemas
    from khoailanggraph.modules.artifacts.infrastructure.kind_schemas import ValueLists


async def search_project_items(  # noqa: PLR0913 - older than the rule
    session: AsyncSession,
    project_id: UUID,
    *,
    query: str,
    kind: str | None = None,
    review_status: str | None = None,
    run_id: UUID | None = None,
    limit: int,
    cursor: int,
) -> tuple[list[schemas.Item], int | None]:
    """The items of a project by text, filtered by kind, review status and run (the items that
    run created or changed); ordered by key, cursor pagination."""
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
    numbering = await numbering_of(session, {row.artifact_id for row in rows})
    views = [item_view(row, numbering) for row in rows]
    if query.strip():
        views = [view for view in views if matches(view, query.strip())]
    return page_of(views, cursor=cursor, limit=limit)


def validate_item_content(
    kind: str,
    content: dict[str, Any],
    plan_values: dict[str, list[str]],
    value_lists: ValueLists,
) -> list[FieldProblem]:
    """The violations of an item edit against its canonical schema and the
    plan vocabulary — the same rules the agent writes go through, so what
    an agent produces and what the API accepts cannot disagree."""
    violations = domain_rules.validate_content(
        kind,
        content,
        value_lists=value_lists,
        plan_values=plan_values,
    )
    return [
        {"field": violation.path or "content", "message": violation.message}
        for violation in violations
    ]


async def list_project_artifacts(  # noqa: PLR0913 - older than the rule
    session: AsyncSession,
    project_id: UUID,
    *,
    kind: str | None = None,
    review_status: str | None = None,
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
    artifact_id: UUID,
    *,
    kind: str | None,
    review_status: str | None,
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
        for entry in read_list(revision.item_versions_json):
            item = await session.get(ArtifactItemRow, UUID(entry["item_id"]))
            if item is not None:
                item_revision = await item_revision_at(session, item.id, int(entry["version"]))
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
    session: AsyncSession, item_id: UUID, version: int | None = None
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
    session: AsyncSession, artifact_id: UUID, version: int | None = None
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
