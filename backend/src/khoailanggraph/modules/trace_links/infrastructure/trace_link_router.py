"""The route of the trace links of a project: the agents make and remove them, a user reads them."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query

from khoailanggraph.domain.entries import LinkType  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.artifacts.infrastructure import schemas, trace_links
from khoailanggraph.modules.projects import OwnsProject
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit

router = APIRouter()


@router.get("/projects/{project_id}/trace-links", dependencies=[OwnsProject])
async def list_project_trace_links(
    project_id: UUID,
    db: deps.DbSession,
    *,
    link_type: Annotated[LinkType | None, Query()] = None,
    source_item_id: Annotated[UUID | None, Query()] = None,
    target_item_id: Annotated[UUID | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.TraceLink]:
    """The current links of the project, with both ends live; the optional filters keep one link
    type or one end."""
    chosen = trace_links.LinkFilter(link_type, source_item_id, target_item_id)
    links, next_cursor = await trace_links.page_project_links(
        db, project_id, chosen, cursor=cursor, limit=limit
    )
    return Page(items=links, next_cursor=next_cursor)
