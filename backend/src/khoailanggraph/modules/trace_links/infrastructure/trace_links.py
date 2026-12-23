"""The current trace links of a project: those whose two ends are live items."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import aliased

from khoailanggraph.modules.artifacts.infrastructure import schemas
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, TraceLinkRow
from khoailanggraph.platform.paging import fetch_page

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.domain.entries import LinkType


@dataclass(frozen=True)
class LinkFilter:
    """The links of a project that a list keeps: of one type, from one item, to one item, or all."""

    link_type: LinkType | None = None
    source_item_id: UUID | None = None
    target_item_id: UUID | None = None


def _statement(project_id: UUID, chosen: LinkFilter) -> Select[TraceLinkRow]:
    """The current links of a project whose two ends are live items, by source key, type, target
    key and id."""
    source = aliased(ArtifactItemRow, name="source_item")
    target = aliased(ArtifactItemRow, name="target_item")
    statement = (
        select(TraceLinkRow)
        .join(source, source.id == TraceLinkRow.source_item_id)
        .join(target, target.id == TraceLinkRow.target_item_id)
        .where(
            TraceLinkRow.project_id == project_id,
            TraceLinkRow.deleted_at.is_(None),
            source.deleted_at.is_(None),
            target.deleted_at.is_(None),
        )
        .order_by(source.key, TraceLinkRow.link_type, target.key, TraceLinkRow.id)
    )
    if chosen.link_type is not None:
        statement = statement.where(TraceLinkRow.link_type == chosen.link_type)
    if chosen.source_item_id is not None:
        statement = statement.where(TraceLinkRow.source_item_id == chosen.source_item_id)
    if chosen.target_item_id is not None:
        statement = statement.where(TraceLinkRow.target_item_id == chosen.target_item_id)
    return statement


async def current_links(session: AsyncSession, project_id: UUID) -> list[TraceLinkRow]:
    """Every current link of a project whose two ends are live items."""
    return list((await session.scalars(_statement(project_id, LinkFilter()))).all())


def link_view(link: TraceLinkRow) -> schemas.TraceLink:
    """A trace link as the client reads it."""
    return schemas.TraceLink(
        id=str(link.id),
        source_item_id=str(link.source_item_id),
        target_item_id=str(link.target_item_id),
        link_type=link.link_type,
        target_version=link.target_version,
        source_quote=link.source_quote,
        target_quote=link.target_quote,
        note=link.note,
    )


async def page_project_links(
    session: AsyncSession, project_id: UUID, chosen: LinkFilter, *, cursor: int, limit: int
) -> tuple[list[schemas.TraceLink], int | None]:
    """One page of the current trace links of a project that the filter keeps."""
    rows, next_cursor = await fetch_page(
        session, _statement(project_id, chosen), cursor=cursor, limit=limit
    )
    return [link_view(link) for link in rows], next_cursor
