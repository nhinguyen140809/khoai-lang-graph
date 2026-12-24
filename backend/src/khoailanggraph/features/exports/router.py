"""The routes of the exports of a project: start one, read it and download its file."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from khoailanggraph.features.exports import renderers, schemas, service
from khoailanggraph.features.exports.dependencies import (
    ExportFiles,  # noqa: TC001 - FastAPI reads the annotation at run time
    OwnedExport,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.projects import OwnedProjectSnapshot, OwnsProject
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

router = APIRouter(tags=["exports"])


def _file_url(request: Request) -> Callable[[UUID], str]:
    """What gives the address of the file of an export, from its id."""
    return lambda export_id: path_to(request, download_export, export_id=export_id)


@router.post(
    "/projects/{project_id}/exports", status_code=HTTPStatus.CREATED, response_model=schemas.Export
)
@raises(ErrorCode.INVALID_STATE)
async def create_export(
    project: OwnedProjectSnapshot,
    body: schemas.ExportBody,
    request: Request,
    files: ExportFiles,
    user: CurrentUser,
    db: deps.DbSession,
    idempotent: Idempotent,
) -> Any:  # noqa: ANN401 - older than the rule
    """Create a document: a template of the workflow and one of its formats. The file is rendered
    from the current versions of the documents **during this request**, so the answer is `201`
    with an export that is already `ready`; `included_artifacts` names the exact versions it holds.
    A repeated request with the same `Idempotency-Key` gives the first answer and makes no second
    export."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    row = await service.create_export(
        db,
        store=files,
        project=project,
        user_id=user.id,
        body=body,
    )
    return await idempotent.remember(
        HTTPStatus.CREATED,
        service.export_view(row, _file_url(request)).model_dump(mode="json"),
        {"Location": path_to(request, get_export, export_id=row.id)},
    )


@router.get("/projects/{project_id}/exports", dependencies=[OwnsProject])
async def list_exports(
    project_id: UUID,
    request: Request,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Export]:
    """The exports of a project, newest first."""
    items, next_cursor = await service.list_exports(
        db, project_id, cursor=cursor, limit=limit, file_url=_file_url(request)
    )
    return Page(items=items, next_cursor=next_cursor)


@router.get("/exports/{export_id}")
async def get_export(
    row: OwnedExport,
    request: Request,
) -> schemas.Export:
    """The status of an export; a ready one carries the address of its file."""
    return service.export_view(row, _file_url(request))


@router.get("/exports/{export_id}/file")
async def download_export(
    row: OwnedExport,
    files: ExportFiles,
) -> FileResponse:
    """The file of a ready export, as a download."""
    path = service.file_path(files, row)
    return FileResponse(
        path,
        media_type=renderers.MEDIA_TYPES[row.format],
        filename=row.file_name,
    )
