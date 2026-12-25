"""The trace links of a project as one reads them: a page of the links, the matrix, the coverage,
and the chains of an item or an artifact."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.trace_links.domain import messages, traceability
from khoailanggraph.modules.trace_links.domain.trace_link import (
    LinkFilter,
    TraceLink,
    live_links_in_order,
)
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId, ProjectId
from khoailanggraph.shared.types.errors import not_found, validation_failed

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.domain.entries import ItemEntry
    from khoailanggraph.modules.artifacts import ItemDirectory
    from khoailanggraph.modules.trace_links.application.ports import (
        TraceLinkReadRepository,
        WorkflowLinkTypes,
    )
    from khoailanggraph.modules.trace_links.domain.traceability import TraceabilityView


@dataclass(frozen=True, slots=True)
class ChainTrace:
    """The items that the chains reach and the links between them."""

    items: list[ItemEntry]
    links: list[TraceLink]


@dataclass(frozen=True, slots=True)
class _ProjectGraph:
    """The graph of the live items of a project, with the items and the links it was built from,
    by their ids."""

    graph: traceability.Graph
    items: dict[str, ItemEntry]
    links: dict[str, TraceLink]


# Each direction of a trace by its name in the query.
_DIRECTIONS: dict[str, traceability.Direction] = {
    "backward": "backward",
    "forward": "forward",
    "both": "both",
}


def direction_named(name: str) -> traceability.Direction:
    """The direction of a trace by its name in a query; fails validation for an unknown name."""
    if name not in _DIRECTIONS:
        raise validation_failed(messages.DIRECTION_INVALID)
    return _DIRECTIONS[name]


class Traceability:
    """The reads of the trace links of a project, with both ends of each link live."""

    def __init__(
        self, items: ItemDirectory, links: TraceLinkReadRepository, link_types: WorkflowLinkTypes
    ) -> None:
        self._items = items
        self._links = links
        self._link_types = link_types

    async def live_links(self, project_id: ProjectId, chosen: LinkFilter) -> list[TraceLink]:
        """The current links of a project that the filter keeps, with both ends live, by source
        key, type, target key and id."""
        item_keys = await self._items.live_item_keys(project_id)
        return live_links_in_order(await self._links.current_links(project_id, chosen), item_keys)

    async def matrix(self, project_id: ProjectId) -> TraceabilityView:
        """Rows of `derived_from` chains from the top of the derivation to the interview; the
        columns come from the workflow definition."""
        project = await self._graph_of(project_id)
        return traceability.matrix(project.graph, self._chain())

    async def coverage(self, project_id: ProjectId) -> TraceabilityView:
        """The items of a project that need attention, by the reason."""
        project = await self._graph_of(project_id)
        return traceability.coverage(project.graph, self._chain())

    async def item_trace(
        self, item_id: ItemId, *, direction: traceability.Direction, depth: int
    ) -> ChainTrace:
        """The chain of one item, walked `depth` links backward, forward or both."""
        item = await self._items.live_item(item_id)
        if item is None:
            raise not_found(messages.ITEM_NOT_FOUND)
        return await self._trace_of(
            item.project_id, lambda start: start.id == item.id, direction, depth
        )

    async def artifact_trace(
        self, artifact_id: ArtifactId, *, direction: traceability.Direction, depth: int | None
    ) -> ChainTrace:
        """The chains of all the items of one artifact in one answer."""
        artifact = await self._items.live_artifact(artifact_id)
        if artifact is None:
            raise not_found(messages.ARTIFACT_NOT_FOUND)
        return await self._trace_of(
            artifact.project_id, lambda start: start.artifact_id == artifact.id, direction, depth
        )

    def _chain(self) -> traceability.Chain:
        return traceability.Chain.of(self._link_types())

    async def _trace_of(
        self,
        project_id: str,
        is_start: Callable[[ItemEntry], bool],
        direction: traceability.Direction,
        depth: int | None,
    ) -> ChainTrace:
        """The chains from the live items of the project for which `is_start` holds."""
        project = await self._graph_of(ProjectId(UUID(project_id)))
        nodes, edges = traceability.trace(
            project.graph,
            [item.id for item in project.items.values() if is_start(item)],
            direction,
            depth,
        )
        return ChainTrace(
            items=[project.items[node.id] for node in nodes],
            links=[project.links[edge.id] for edge in edges],
        )

    async def _graph_of(self, project_id: ProjectId) -> _ProjectGraph:
        """The live items of a project and the current links between them."""
        items = {item.id: item for item in await self._items.live_items_of_project(project_id)}
        links = live_links_in_order(
            await self._links.current_links(project_id, LinkFilter()),
            {item.id: item.key for item in items.values()},
        )
        return _ProjectGraph(
            graph=traceability.Graph(
                nodes={item.id: self._node(item) for item in items.values()},
                edges=[_edge(link) for link in links],
            ),
            items=items,
            links={link.id: link for link in links},
        )

    def _node(self, item: ItemEntry) -> traceability.Node:
        return traceability.Node(
            id=item.id,
            key=item.key,
            kind=item.kind,
            version=item.version,
            review_status=item.review_status,
            title=self._items.title_of(item),
        )


def _edge(link: TraceLink) -> traceability.Edge:
    return traceability.Edge(
        id=link.id,
        source=link.source_item_id,
        target=link.target_item_id,
        link_type=link.link_type,
        target_version=link.target_version,
    )
