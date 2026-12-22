"""Document routes: upload, list, read, soft delete."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from khoailanggraph.features.documents import schemas, service
from khoailanggraph.features.documents.dependencies import (
    OwnsDocument,
    Uploads,
)
from khoailanggraph.features.projects import OwnsProject
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["documents"])


@router.post(
    "/projects/{project_id}/documents",
    status_code=201,
    response_model=schemas.DocumentDetail,
    dependencies=[OwnsProject],
)
@raises(ErrorCode.TOO_LARGE, ErrorCode.UNSUPPORTED_FORMAT)
async def upload_document(
    project_id: UUID,
    request: Request,
    uploads: Uploads,
    file: UploadFile,
    title: Annotated[str | None, Form()] = None,
    first_version_id: Annotated[UUID | None, Form()] = None,
) -> JSONResponse:
    """Upload one source document.

    The bytes land on the configured store; the response carries the parsed
    metadata and the server-extracted text, never the raw bytes, with a
    `Location` header on the created document.
    """
    detail = await uploads.save(project_id, file, title=title, first_version_id=first_version_id)
    return JSONResponse(
        status_code=201,
        content=detail.model_dump(mode="json"),
        headers={"Location": path_to(request, get_document, document_id=detail.id)},
    )


@router.get("/projects/{project_id}/documents", dependencies=[OwnsProject])
async def list_documents(
    project_id: UUID,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.Document]:
    """The documents of the project, newest first, one page at a time."""
    documents, next_cursor = await service.list_documents(
        db, project_id, limit=limit, cursor=cursor
    )
    return Page(items=documents, next_cursor=next_cursor)


@router.get("/documents/{document_id}", dependencies=[OwnsDocument])
async def get_document(
    document_id: UUID,
    db: deps.DbSession,
    version: Annotated[int | None, Query()] = None,
) -> schemas.DocumentDetail:
    """One document with its versions; `?version=` reads any stored text."""
    return await service.document_detail(db, document_id, version_requested=version)


@router.delete("/documents/{document_id}", status_code=204, dependencies=[OwnsDocument])
async def delete_document(
    document_id: UUID,
    db: deps.DbSession,
) -> Response:
    """Soft delete: the lists leave it, the versions stay readable."""
    await service.delete_document(db, document_id)
    return Response(status_code=204)
