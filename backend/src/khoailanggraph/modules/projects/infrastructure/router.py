"""The routes of the projects of the user."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 - FastAPI reads the annotation at run time
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from khoailanggraph.domain.statuses import ProjectStatus
from khoailanggraph.features import model_catalog  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.projects import messages, schemas, service
from khoailanggraph.features.projects.dependencies import OwnedProject  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.projects.service import ROLLUP_ORDER
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.errors import ErrorCode, field_invalid, invalid_request

# The values a project list may be filtered by: the rollup statuses and "none" for no run yet.
ROLLUP_FILTERS = ("none", *ROLLUP_ORDER)

router = APIRouter(tags=["projects"])


@router.get("/projects")
@raises(ErrorCode.INVALID_REQUEST)
async def list_projects(
    user: CurrentUser,
    db: deps.DbSession,
    *,
    status: Annotated[ProjectStatus, Query()] = ProjectStatus.ACTIVE,
    rollup_run_status: Annotated[list[str] | None, Query()] = None,
    last_activity_after: Annotated[datetime | None, Query()] = None,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.ProjectSummary]:
    """The projects of the user with one status, the latest activity first. `rollup_run_status`
    may be given several times (`none` matches a project without a run); `last_activity_after`
    keeps the projects with activity after a time."""
    unknown = [value for value in rollup_run_status or [] if value not in ROLLUP_FILTERS]
    if unknown:
        msg = f"rollup_run_status must be one of {', '.join(ROLLUP_FILTERS)}."
        raise invalid_request(msg)
    filters = service.ProjectFilters(
        status=status,
        rollup_run_statuses=rollup_run_status,
        last_activity_after=last_activity_after,
    )
    views, next_cursor = await service.list_projects(
        db, UUID(str(user.id)), filters, cursor=cursor, limit=limit
    )
    return Page(items=views, next_cursor=next_cursor)


@router.post("/projects", status_code=201, response_model=schemas.ProjectSummary)
async def create_project(
    body: schemas.ProjectBody,
    request: Request,
    user: CurrentUser,
    db: deps.DbSession,
    idempotent: Idempotent,
) -> Any:  # noqa: ANN401 - older than the rule
    """Create a project. The name is optional: without it, the first run names the project from
    its initial intent. A language left out is the default language of the user. A repeated
    request with the same `Idempotency-Key` gives the first answer and creates nothing."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    name = None if body.name is None else body.name.strip()
    if name == "":
        raise field_invalid(field="name", message=messages.NAME_EMPTY)
    row = await service.create_project(
        db,
        user.id,
        schemas.ProjectBody(
            name=name, description=body.description, output_language=body.output_language
        ),
    )
    view = await service.project_view(db, row)
    return await idempotent.remember(
        201,
        view.model_dump(mode="json"),
        {"Location": path_to(request, get_project, project_id=row.id)},
    )


@router.get("/projects/{project_id}")
async def get_project(
    row: OwnedProject,
    db: deps.DbSession,
) -> schemas.ProjectSummary:
    """One project with the derived counts the project list shows."""
    return await service.project_view(db, row)


@router.patch("/projects/{project_id}")
async def update_project(
    row: OwnedProject,
    body: schemas.ProjectPatch,
    db: deps.DbSession,
    models: model_catalog.ServedModels,
) -> schemas.ProjectSummary:
    """Change the name, description, status, run settings or model overrides of a project."""
    await service.update_project(db, row, body, models)
    return await service.project_view(db, row)


@router.delete("/projects/{project_id}", status_code=204)
@raises(ErrorCode.INVALID_STATE)
async def delete_project(
    row: OwnedProject,
    db: deps.DbSession,
) -> Response:
    """Soft delete a project; one with an unfinished run answers 409."""
    await service.delete_project(db, row)
    return Response(status_code=204)
