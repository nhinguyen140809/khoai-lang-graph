"""The trace links of a project as the client reads them: the matrix, the coverage and the trace of
an item or of an artifact."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import latest_definition
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure import schemas, traceability
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
)
from khoailanggraph.modules.artifacts.infrastructure.trace_links import current_links, link_view
from khoailanggraph.modules.artifacts.infrastructure.views import item_title
from khoailanggraph.platform.ids import UUID
from khoailanggraph.platform.json_bytes import read_object
from khoailanggraph.shared.types.errors import not_found, validation_failed

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def _graph_of(
    session: AsyncSession, project_id: UUID
) -> tuple[traceability.Graph, dict[str, ArtifactItemRow]]:
    """The live items of a project and the current links between them."""
    rows = list(
        (
            await session.scalars(
                select(ArtifactItemRow)
                .where(
                    ArtifactItemRow.project_id == project_id,
                    ArtifactItemRow.deleted_at.is_(None),
                )
                .order_by(ArtifactItemRow.key)
            )
        ).all()
    )
    by_id = {str(row.id): row for row in rows}
    nodes = {
        key: traceability.Node(
            id=key,
            key=str(row.key),
            kind=str(row.kind),
            version=row.version,
            review_status=str(row.review_status),
            title=item_title(row),
        )
        for key, row in by_id.items()
    }
    edges = [
        traceability.Edge(
            id=str(link.id),
            source=str(link.source_item_id),
            target=str(link.target_item_id),
            link_type=str(link.link_type),
            target_version=link.target_version,
        )
        for link in await current_links(session, project_id)
        if str(link.source_item_id) in nodes and str(link.target_item_id) in nodes
    ]
    return traceability.Graph(nodes=nodes, edges=edges), by_id


async def traceability_matrix(session: AsyncSession, project_id: UUID) -> schemas.Matrix:
    """Rows of `derived_from` chains from the top of the derivation to the interview; the
    columns come from the workflow definition."""
    graph, _rows = await _graph_of(session, project_id)
    return schemas.Matrix.model_validate(
        traceability.matrix(
            graph, traceability.Chain.of(latest_definition().documents.link_types())
        )
    )


async def traceability_coverage(session: AsyncSession, project_id: UUID) -> schemas.Coverage:
    """The items of a project that need attention, by the reason."""
    graph, _rows = await _graph_of(session, project_id)
    return schemas.Coverage.model_validate(
        traceability.coverage(
            graph, traceability.Chain.of(latest_definition().documents.link_types())
        )
    )


# Each direction of a trace by its name in the query.
_DIRECTIONS: dict[str, traceability.Direction] = {
    "backward": "backward",
    "forward": "forward",
    "both": "both",
}


def _parse_direction(direction: str) -> traceability.Direction:
    if direction not in _DIRECTIONS:
        raise validation_failed(messages.DIRECTION_INVALID)
    return _DIRECTIONS[direction]


async def _trace_of(
    session: AsyncSession,
    project_id: UUID,
    starts: list[str],
    direction: str,
    depth: int | None,
) -> schemas.Trace:
    graph, rows = await _graph_of(session, project_id)
    nodes, edges = traceability.trace(
        graph,
        [start for start in starts if start in graph.nodes],
        _parse_direction(direction),
        depth,
    )
    links = {str(link.id): link for link in await current_links(session, project_id)}
    return schemas.Trace(
        items=[
            schemas.TraceItem(
                id=node.id,
                artifact_id=str(rows[node.id].artifact_id),
                key=node.key,
                kind=node.kind,
                version=node.version,
                review_status=node.review_status,
                content=read_object(rows[node.id].content_json),
            )
            for node in nodes
        ],
        links=[link_view(links[edge.id]) for edge in edges],
    )


async def item_trace(
    session: AsyncSession, item_id: UUID, *, direction: str, depth: int
) -> schemas.Trace:
    """The chain of one item, walked `depth` links backward, forward or both."""
    row = await session.get(ArtifactItemRow, item_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ITEM_NOT_FOUND)
    return await _trace_of(session, UUID(str(row.project_id)), [str(item_id)], direction, depth)


async def artifact_trace(
    session: AsyncSession, artifact_id: UUID, *, direction: str, depth: int | None
) -> schemas.Trace:
    """The chains of all the items of one artifact in one answer."""
    row = await session.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    items = (
        await session.scalars(
            select(ArtifactItemRow.id).where(
                ArtifactItemRow.artifact_id == artifact_id, ArtifactItemRow.deleted_at.is_(None)
            )
        )
    ).all()
    return await _trace_of(
        session, UUID(str(row.project_id)), [str(item) for item in items], direction, depth
    )
