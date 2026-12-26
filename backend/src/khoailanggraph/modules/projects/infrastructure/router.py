"""The routes of the projects of the user."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 - FastAPI reads the annotation at run time
from http import HTTPStatus
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse  # noqa: TC002 - FastAPI reads the annotation at run time

from khoailanggraph.modules.projects.application.project_summaries import ProjectFilters
from khoailanggraph.modules.projects.application.projects import ProjectDraft
from khoailanggraph.modules.projects.domain.project import ProjectStatus
from khoailanggraph.modules.projects.infrastructure import schemas
from khoailanggraph.modules.projects.infrastructure.dependencies import (  # noqa: TC001 - FastAPI reads the annotation at run time
    OwnedProject,
    UserProjects,
    UserProjectSummaries,
)
from khoailanggraph.shared.database.paging import page_of
from khoailanggraph.shared.http.idempotent_requests.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.paths import path_to
from khoailanggraph.shared.http.responses.field_names import api_field_names, renamed_first_part
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import ErrorCode, invalid_request

if TYPE_CHECKING:
    from collections.abc import Sequence

router = APIRouter(tags=["projects"])

# The value of `rollup_run_status` that matches a project without a run.
_NO_RUN = "none"
_ROLLUP_FILTER_UNKNOWN = "rollup_run_status must be one of {values}."
# The fields of a project under their names in a request.
_PROJECT_FIELDS = renamed_first_part(schemas.PROJECT_API_NAMES)


def _rollup_filter(
    given: list[str] | None, known: Sequence[RunStatus]
) -> tuple[RunStatus | None, ...]:
    """The rollup statuses that a list keeps, None for a project without a run; `400` for a value
    that names no status."""
    allowed = (_NO_RUN, *known)
    if any(value not in allowed for value in given or ()):
        raise invalid_request(_ROLLUP_FILTER_UNKNOWN.format(values=", ".join(allowed)))
    return tuple(None if value == _NO_RUN else RunStatus(value) for value in given or ())


@router.get("/projects")
@raises(ErrorCode.INVALID_REQUEST)
async def list_projects(
    user: CurrentUser,
    summaries_of_user: UserProjectSummaries,
    *,
    status: Annotated[ProjectStatus, Query()] = ProjectStatus.ACTIVE,
    rollup_run_status: Annotated[list[str] | None, Query()] = None,
    last_activity_after: Annotated[datetime | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.ProjectSummaryResponse]:
    """The projects of the user with one status, the latest activity first. `rollup_run_status`
    may be given several times (`none` matches a project without a run); `last_activity_after`
    keeps the projects with activity after a time."""
    summaries = await summaries_of_user.summaries(
        user.id,
        ProjectFilters(
            status=status,
            rollup_run_statuses=_rollup_filter(
                rollup_run_status, summaries_of_user.rollup_status_order()
            ),
            last_activity_after=last_activity_after,
        ),
    )
    views, next_cursor = page_of(
        [schemas.summary_response(summary) for summary in summaries], cursor=cursor, limit=limit
    )
    return Page.by_position(items=views, next_position=next_cursor)


@router.post(
    "/projects", status_code=HTTPStatus.CREATED, response_model=schemas.ProjectSummaryResponse
)
async def create_project(
    body: schemas.CreateProjectBody,
    request: Request,
    user: CurrentUser,
    projects: UserProjects,
    summaries: UserProjectSummaries,
    idempotent: Idempotent,
) -> JSONResponse:
    """Create a project. The name is optional: without it, the first run names the project from
    its initial intent. A language left out is the default language of the user. A repeated
    request with the same `Idempotency-Key` gives the first answer and creates nothing."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    project = await projects.create(
        user.id,
        ProjectDraft(
            name=body.name, description=body.description, output_language=body.output_language
        ),
    )
    view = schemas.summary_response(await summaries.summary(project))
    return await idempotent.remember(
        201,
        view.model_dump(mode="json"),
        {"Location": path_to(request, get_project, project_id=project.id)},
    )


@router.get("/projects/{project_id}")
async def get_project(
    project: OwnedProject, summaries: UserProjectSummaries
) -> schemas.ProjectSummaryResponse:
    """One project with the derived counts the project list shows."""
    return schemas.summary_response(await summaries.summary(project))


@router.patch("/projects/{project_id}")
async def update_project(
    project: OwnedProject,
    body: schemas.ProjectPatch,
    projects: UserProjects,
    summaries: UserProjectSummaries,
) -> schemas.ProjectSummaryResponse:
    """Change the name, description, status, run defaults or model overrides of a project."""
    with api_field_names(_PROJECT_FIELDS):
        changed = await projects.update(project, schemas.project_changes(body))
    return schemas.summary_response(await summaries.summary(changed))


@router.delete("/projects/{project_id}", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.INVALID_STATE)
async def delete_project(project: OwnedProject, projects: UserProjects) -> Response:
    """Soft delete a project; one with an unfinished run answers 409."""
    await projects.delete(project)
    return Response(status_code=HTTPStatus.NO_CONTENT)
