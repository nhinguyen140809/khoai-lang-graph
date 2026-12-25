"""The current trace links of the projects, read with the session of a request."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.trace_links.application.ports import TraceLinkReadRepository
from khoailanggraph.modules.trace_links.domain.trace_link import TraceLink
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow
from khoailanggraph.shared.types.workflow_kinds import LinkType

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.trace_links.domain.trace_link import LinkFilter
    from khoailanggraph.shared.types.aggregate_ids import ProjectId


class SqlTraceLinkReadRepository(TraceLinkReadRepository):
    """The current trace links, through the session of the caller."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def current_links(self, project_id: ProjectId, chosen: LinkFilter) -> list[TraceLink]:
        """The current links of a project that the filter keeps, whatever their ends."""
        statement = select(TraceLinkRow).where(
            TraceLinkRow.project_id == project_id, TraceLinkRow.deleted_at.is_(None)
        )
        if chosen.link_type is not None:
            statement = statement.where(TraceLinkRow.link_type == chosen.link_type)
        if chosen.source_item_id is not None:
            statement = statement.where(TraceLinkRow.source_item_id == chosen.source_item_id)
        if chosen.target_item_id is not None:
            statement = statement.where(TraceLinkRow.target_item_id == chosen.target_item_id)
        return [_trace_link(row) for row in (await self._session.scalars(statement)).all()]


def _trace_link(row: TraceLinkRow) -> TraceLink:
    return TraceLink(
        id=str(row.id),
        source_item_id=str(row.source_item_id),
        target_item_id=str(row.target_item_id),
        link_type=LinkType(row.link_type),
        target_version=row.target_version,
        source_quote=row.source_quote,
        target_quote=row.target_quote,
        note=row.note,
    )
