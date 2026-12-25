"""The routes of the trace links of a project: the links themselves, the matrix and the coverage of
the traceability, and the chains of an item or an artifact."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query

from khoailanggraph.modules.projects import OwnsProject
from khoailanggraph.modules.trace_links.application.traceability import direction_named
from khoailanggraph.modules.trace_links.domain.trace_link import LinkFilter
from khoailanggraph.modules.trace_links.infrastructure import schemas, views
from khoailanggraph.modules.trace_links.infrastructure.dependencies import (
    OpensArtifact,
    OpensItemOrDeleted,
    TraceabilityReads,
)
from khoailanggraph.platform.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.platform.paging import page_of
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId, ProjectId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.workflow_kinds import LinkType  # noqa: TC001 - FastAPI reads the annotation at run time

router = APIRouter(tags=["traceability"])


@router.get("/projects/{project_id}/trace-links", dependencies=[OwnsProject])
async def list_project_trace_links(
    project_id: ProjectId,
    reads: TraceabilityReads,
    *,
    link_type: Annotated[LinkType | None, Query()] = None,
    source_item_id: Annotated[UUID | None, Query()] = None,
    target_item_id: Annotated[UUID | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.TraceLink]:
    """The current links of the project, with both ends live; the optional filters keep one link
    type or one end."""
    chosen = LinkFilter(link_type, source_item_id, target_item_id)
    links = await reads.live_links(project_id, chosen)
    page, next_cursor = page_of(links, cursor=cursor, limit=limit)
    return Page(items=[views.link_view(link) for link in page], next_cursor=next_cursor)


@router.get("/projects/{project_id}/traceability/matrix", dependencies=[OwnsProject])
async def traceability_matrix(
    project_id: ProjectId,
    reads: TraceabilityReads,
) -> schemas.Matrix:
    """Rows of `derived_from` chains from the top of the derivation down to the interview;
    the columns come from the workflow definition."""
    return views.matrix_view(await reads.matrix(project_id))


@router.get(
    "/projects/{project_id}/traceability/coverage",
    response_model_exclude_none=True,
    dependencies=[OwnsProject],
)
async def traceability_coverage(
    project_id: ProjectId,
    reads: TraceabilityReads,
) -> schemas.Coverage:
    """The items that need attention: requirements with no user story, requirements
    with no source, and items whose links to a changed target need a check."""
    return views.coverage_view(await reads.coverage(project_id))


@router.get("/items/{item_id}/trace", dependencies=[OpensItemOrDeleted])
async def item_trace(
    item_id: ItemId,
    reads: TraceabilityReads,
    *,
    direction: Annotated[str, Query()] = "both",
    depth: Annotated[int, Query(ge=1, le=100)] = 5,
) -> schemas.Trace:
    """The chain of one item: the items found and the links between them, walked `depth`
    links backward (where it came from), forward (what was built from it) or both."""
    return views.trace_view(
        await reads.item_trace(item_id, direction=direction_named(direction), depth=depth)
    )


@router.get("/artifacts/{artifact_id}/trace", dependencies=[OpensArtifact])
async def artifact_trace(
    artifact_id: ArtifactId,
    reads: TraceabilityReads,
    *,
    direction: Annotated[str, Query()] = "both",
    depth: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> schemas.Trace:
    """The chains of all the items of one artifact, from the interview to the backlog, in one
    answer; without `depth` a chain goes to its end."""
    trace = await reads.artifact_trace(
        artifact_id, direction=direction_named(direction), depth=depth
    )
    return views.trace_view(trace)
