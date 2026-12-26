"""The routes of the threads: the conversations of a project."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from khoailanggraph.modules.projects.adapters import OwnsProject
from khoailanggraph.modules.threads.infrastructure.api import schemas
from khoailanggraph.modules.threads.infrastructure.api.dependencies import (  # noqa: TC001 - FastAPI reads the annotation at run time
    OwnedThread,
    UserThreads,
    UserThreadSummaries,
)
from khoailanggraph.shared.http.paths import path_to
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["threads"])


@router.get("/projects/{project_id}/threads", dependencies=[OwnsProject])
async def list_threads(
    project_id: ProjectId,
    user: CurrentUser,
    summaries: UserThreadSummaries,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.ThreadSummaryResponse]:
    """The threads of the project, the latest message first."""
    page = await summaries.of_project(project_id, user.id, cursor=cursor, limit=limit)
    return Page.by_position(
        items=[schemas.summary_response(summary) for summary in page.summaries],
        next_position=page.next_cursor,
    )


@router.post(
    "/projects/{project_id}/threads", status_code=HTTPStatus.CREATED, dependencies=[OwnsProject]
)
async def create_thread(
    project_id: ProjectId,
    request: Request,
    user: CurrentUser,
    threads: UserThreads,
    summaries: UserThreadSummaries,
    response: Response,
) -> schemas.ThreadSummaryResponse:
    """Create an empty thread; 201 with its path in `Location`."""
    thread = await threads.create(project_id, user.id)
    response.headers["Location"] = path_to(request, get_thread, thread_id=thread.id)
    return schemas.summary_response(await summaries.of_thread(thread))


@router.get("/threads")
async def list_user_threads(
    user: CurrentUser,
    summaries: UserThreadSummaries,
    project_id: Annotated[ProjectId | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.ThreadSummaryResponse]:
    """The threads of the user across their projects, `?project_id=` keeps those of one project;
    the latest message first."""
    page = await summaries.of_user(user.id, project_id, cursor=cursor, limit=limit)
    return Page.by_position(
        items=[schemas.summary_response(summary) for summary in page.summaries],
        next_position=page.next_cursor,
    )


@router.patch("/threads/{thread_id}")
async def update_thread(
    thread: OwnedThread,
    body: schemas.ThreadPatch,
    threads: UserThreads,
    summaries: UserThreadSummaries,
) -> schemas.ThreadSummaryResponse:
    """Change the title or the status of a thread."""
    changed = await threads.update(thread, schemas.thread_changes(body))
    return schemas.summary_response(await summaries.of_thread(changed))


@router.delete("/threads/{thread_id}", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.INVALID_STATE)
async def delete_thread(thread: OwnedThread, threads: UserThreads) -> Response:
    """Delete a thread; one with a run that is not finished answers 409."""
    await threads.delete(thread)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.get("/threads/{thread_id}")
async def get_thread(
    thread: OwnedThread, summaries: UserThreadSummaries
) -> schemas.ThreadSummaryResponse:
    """One thread, with its run that is not finished and the status of its latest run."""
    return schemas.summary_response(await summaries.of_thread(thread))
