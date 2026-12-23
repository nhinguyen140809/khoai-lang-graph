"""The routes of the threads: the conversations of a project."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from khoailanggraph.features.projects import OwnsProject
from khoailanggraph.features.threads import schemas, service
from khoailanggraph.features.threads.dependencies import OwnedThread  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["threads"])


@router.get("/projects/{project_id}/threads", dependencies=[OwnsProject])
async def list_threads(
    project_id: UUID,
    user: CurrentUser,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.ThreadSummary]:
    """The conversation of the project, newest message first."""
    views, next_cursor = await service.list_threads(
        db,
        project_id=project_id,
        owner_id=UUID(str(user.id)),
        cursor=cursor,
        limit=limit,
    )
    return Page(items=views, next_cursor=next_cursor)


@router.post("/projects/{project_id}/threads", status_code=201, dependencies=[OwnsProject])
async def create_thread(
    project_id: UUID,
    request: Request,
    user: CurrentUser,
    db: deps.DbSession,
    response: Response,
) -> schemas.ThreadSummary:
    """Create the empty conversation; 201 + Location."""
    row = await service.create_thread(
        db,
        project_id=project_id,
        owner_id=UUID(str(user.id)),
        created_by=UUID(str(user.id)),
    )
    response.headers["Location"] = path_to(request, get_thread, thread_id=row.id)
    return await service.thread_view(db, row)


@router.get("/threads")
async def list_user_threads(
    user: CurrentUser,
    db: deps.DbSession,
    project_id: Annotated[UUID | None, Query()] = None,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.ThreadSummary]:
    """The threads of the user across their projects, `?project_id=` keeps one project's;
    newest message first."""
    views, next_cursor = await service.list_user_threads(
        db, owner_id=UUID(str(user.id)), project_id=project_id, cursor=cursor, limit=limit
    )
    return Page(items=views, next_cursor=next_cursor)


@router.patch("/threads/{thread_id}")
async def update_thread(
    row: OwnedThread,
    body: schemas.ThreadPatch,
    db: deps.DbSession,
) -> schemas.ThreadSummary:
    """Change the title or the status of a thread."""
    await service.update_thread(db, row, body)
    return await service.thread_view(db, row)


@router.delete("/threads/{thread_id}", status_code=204)
@raises(ErrorCode.INVALID_STATE)
async def delete_thread(
    row: OwnedThread,
    db: deps.DbSession,
) -> Response:
    """Soft delete a thread; one with an unfinished run answers 409."""
    await service.delete_thread(db, row)
    return Response(status_code=204)


@router.get("/threads/{thread_id}")
async def get_thread(
    row: OwnedThread,
    db: deps.DbSession,
) -> schemas.ThreadSummary:
    """One thread, with its unfinished run and the status of its latest run."""
    return await service.thread_view(db, row)
