"""The routes of the exports of a project: create one, read it and download its file."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

from khoailanggraph.modules.exports.application.export_creation import ExportRequest
from khoailanggraph.modules.exports.infrastructure.api.dependencies import (
    OwnedExport,  # noqa: TC001 - FastAPI reads the annotation at run time
    ProjectExportCreation,  # noqa: TC001 - FastAPI reads the annotation at run time
    ProjectExportQueries,  # noqa: TC001 - FastAPI reads the annotation at run time
    UserExportAccess,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.exports.infrastructure.api.schemas import ExportBody, ExportResponse
from khoailanggraph.modules.exports.infrastructure.renderers import FILE_TYPES
from khoailanggraph.modules.projects.adapters import OwnedProjectSnapshot, OwnsProject
from khoailanggraph.shared.http.idempotent_requests.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.paths import path_to
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

router = APIRouter(tags=["exports"])


def _file_url(request: Request) -> Callable[[UUID], str]:
    """What gives the address of the file of an export, from its id."""
    return lambda export_id: path_to(request, download_export, export_id=export_id)


@router.post(
    "/projects/{project_id}/exports", status_code=HTTPStatus.CREATED, response_model=ExportResponse
)
@raises(ErrorCode.INVALID_STATE)
async def create_export(
    project: OwnedProjectSnapshot,
    body: ExportBody,
    request: Request,
    creation: ProjectExportCreation,
    user: CurrentUser,
    idempotent: Idempotent,
) -> JSONResponse:
    """Create a document: a template of the workflow and one of its formats. The file is rendered
    from the current versions of the documents **during this request**, so the answer is `201`
    with an export that is already `ready`; `included_artifacts` names the exact versions it holds.
    A repeated request with the same `Idempotency-Key` gives the first answer and makes no second
    export."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    export = await creation.create(
        ExportRequest(
            project_id=project.id,
            project_name=project.name,
            requested_by=user.id,
            template=body.template,
            format_name=body.format,
        )
    )
    return await idempotent.remember(
        HTTPStatus.CREATED,
        ExportResponse.of(export, _file_url(request)).model_dump(mode="json"),
        {"Location": path_to(request, get_export, export_id=export.id)},
    )


@router.get("/projects/{project_id}/exports", dependencies=[OwnsProject])
async def list_exports(
    project_id: ProjectId,
    request: Request,
    queries: ProjectExportQueries,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[ExportResponse]:
    """The exports of a project, newest first."""
    page = await queries.page_of_project(project_id, cursor=cursor, limit=limit)
    file_url = _file_url(request)
    return Page.by_position(
        items=[ExportResponse.of(export, file_url) for export in page.exports],
        next_position=page.next_cursor,
    )


@router.get("/exports/{export_id}")
async def get_export(export: OwnedExport, request: Request) -> ExportResponse:
    """The status of an export; a ready one carries the address of its file."""
    return ExportResponse.of(export, _file_url(request))


@router.get("/exports/{export_id}/file")
async def download_export(export: OwnedExport, access: UserExportAccess) -> FileResponse:
    """The file of a ready export, as a download."""
    return FileResponse(
        access.file_of(export),
        media_type=FILE_TYPES[export.format].media_type,
        filename=export.file_name,
    )
