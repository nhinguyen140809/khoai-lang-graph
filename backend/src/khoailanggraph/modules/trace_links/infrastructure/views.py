"""The trace links and the views of the traceability as the client reads them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.trace_links.infrastructure import schemas

if TYPE_CHECKING:
    from khoailanggraph.modules.trace_links.application.traceability import ChainTrace
    from khoailanggraph.modules.trace_links.domain.trace_link import TraceLink
    from khoailanggraph.modules.trace_links.domain.traceability import TraceabilityView


def link_view(link: TraceLink) -> schemas.TraceLink:
    """A trace link as the client reads it."""
    return schemas.TraceLink(
        id=link.id,
        source_item_id=str(link.source_item_id),
        target_item_id=str(link.target_item_id),
        link_type=link.link_type,
        target_version=link.target_version,
        source_quote=link.source_quote,
        target_quote=link.target_quote,
        note=link.note,
    )


def trace_view(trace: ChainTrace) -> schemas.Trace:
    """The chains of an item or an artifact as the client reads them."""
    return schemas.Trace(
        items=[
            schemas.TraceItem(
                id=str(item.id),
                artifact_id=str(item.artifact_id),
                key=item.key,
                kind=item.kind,
                version=item.version,
                review_status=item.review_status,
                content=dict(item.content),
            )
            for item in trace.items
        ],
        links=[link_view(link) for link in trace.links],
    )


def matrix_view(matrix: TraceabilityView) -> schemas.Matrix:
    """The matrix of a project as the client reads it."""
    return schemas.Matrix.model_validate(matrix)


def coverage_view(coverage: TraceabilityView) -> schemas.Coverage:
    """The coverage of a project as the client reads it."""
    return schemas.Coverage.model_validate(coverage)
