"""Export routes of docs/API.md §5."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.exports import renderers, schemas, service
from khoailanggraph.features.exports.dependencies import (
    ExportFiles,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.features.projects.service import get_project_row
from khoailanggraph.platform.http import deps, idempotency
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.http.paths import path_to

if TYPE_CHECKING:
    from collections.abc import Callable

router = APIRouter()


def _file_url(request: Request) -> Callable[[UUID], str]:
    """What gives the address of the file of an export, from its id."""
    return lambda export_id: path_to(request, download_export, export_id=export_id)


@router.post("/projects/{project_id}/exports", status_code=201)
async def create_export(
    project_id: UUID,
    body: schemas.ExportBody,
    request: Request,
    files: ExportFiles,
    user: me.CurrentUser,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> Any:  # noqa: ANN401 - older than the rule
    """Create a document: a template of the workflow and one of its formats. The file is rendered
    from the current versions of the documents **during this request**, so the answer is `201`
    with an export that is already `ready`; `included_artifacts` names the exact versions it holds.
    A repeated request with the same `Idempotency-Key` gives the first answer and makes no second
    export."""
    replayed = await idempotency.replay(request, db, UUID(str(user.id)))
    if replayed is not None:
        return replayed
    project = await get_project_row(db, project_id, UUID(str(user.id)))
    row = await service.create_export(
        db,
        store=files,
        project=project,
        user=user,
        body=body,
    )
    return await idempotency.remember(
        request,
        db,
        UUID(str(user.id)),
        201,
        service.export_view(row, _file_url(request)).model_dump(mode="json"),
        {"Location": path_to(request, get_export, export_id=row.id)},
    )


@router.get("/projects/{project_id}/exports")
async def list_exports(
    project_id: UUID,
    request: Request,
    user: me.CurrentUser,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.Export]:
    """The exports of a project, newest first."""
    await get_project_row(db, project_id, UUID(str(user.id)))
    items, next_cursor = await service.list_exports(
        db, project_id, cursor=cursor, limit=limit, file_url=_file_url(request)
    )
    return Page(items=items, next_cursor=next_cursor)


@router.get("/exports/{export_id}")
async def get_export(
    export_id: UUID,
    request: Request,
    user: me.CurrentUser,
    db: deps.DbSession,
) -> schemas.Export:
    """The status of an export; a ready one carries the address of its file."""
    row = await service.get_export_row(db, export_id, UUID(str(user.id)))
    return service.export_view(row, _file_url(request))


@router.get("/exports/{export_id}/file")
async def download_export(
    export_id: UUID,
    files: ExportFiles,
    user: me.CurrentUser,
    db: deps.DbSession,
) -> FileResponse:
    """The file of a ready export, as a download."""
    row = await service.get_export_row(db, export_id, UUID(str(user.id)))
    path = service.file_path(files, row)
    return FileResponse(
        path,
        media_type=renderers.MEDIA_TYPES[row.format],
        filename=row.file_name,
    )
