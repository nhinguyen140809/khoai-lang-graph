"""The route of the trace links of a project: the agents make and remove them, a user reads them."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query

from khoailanggraph.features.artifacts import schemas, service
from khoailanggraph.features.projects import OwnsProject
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.paging import page_of

router = APIRouter()


@router.get("/projects/{project_id}/trace-links", dependencies=[OwnsProject])
async def list_project_trace_links(
    project_id: UUID,
    db: deps.DbSession,
    *,
    link_type: Annotated[str | None, Query()] = None,
    source_item_id: Annotated[UUID | None, Query()] = None,
    target_item_id: Annotated[UUID | None, Query()] = None,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 200,
) -> Page[schemas.TraceLink]:
    """The current links of the project, with both ends live; the optional filters keep one link
    type or one end."""
    links = await service.list_project_links(db, project_id)
    if link_type is not None:
        links = [link for link in links if link.link_type == link_type]
    if source_item_id is not None:
        links = [link for link in links if link.source_item_id == str(source_item_id)]
    if target_item_id is not None:
        links = [link for link in links if link.target_item_id == str(target_item_id)]
    window, next_cursor = page_of(links, cursor=cursor, limit=limit)
    return Page(items=window, next_cursor=next_cursor)
