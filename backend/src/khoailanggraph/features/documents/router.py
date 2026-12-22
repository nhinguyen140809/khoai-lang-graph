"""Document routes: upload, list, read, soft delete (docs/API.md §5)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.documents import messages, schemas, service
from khoailanggraph.features.documents.dependencies import (
    Uploads,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.features.documents.models import SourceDocumentRow
from khoailanggraph.features.projects.service import get_project_row
from khoailanggraph.platform.http import deps
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.errors import not_found

router = APIRouter()


@router.post("/projects/{project_id}/documents", status_code=201)
async def upload_document(
    project_id: UUID,
    request: Request,
    user: me.CurrentUser,
    db: deps.DbSession,
    uploads: Uploads,
    file: UploadFile,
    title: Annotated[str | None, Form()] = None,
    first_version_id: Annotated[UUID | None, Form()] = None,
    _origin: Annotated[None, Depends(deps.check_origin)] = None,
) -> JSONResponse:
    """Upload one source document (§5 Source documents).

    The bytes land on the configured store; the response carries the parsed
    metadata and the server-extracted text, never the raw bytes, with a
    `Location` header on the created document.
    """
    await get_project_row(db, project_id, UUID(str(user.id)))
    detail = await uploads.save(project_id, file, title=title, first_version_id=first_version_id)
    return JSONResponse(
        status_code=201,
        content=detail.model_dump(mode="json"),
        headers={"Location": path_to(request, get_document, document_id=detail.id)},
    )


@router.get("/projects/{project_id}/documents")
async def list_documents(
    project_id: UUID,
    user: me.CurrentUser,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.Document]:
    """Documents of the project, newest first (API.md envelope)."""
    await get_project_row(db, project_id, UUID(str(user.id)))
    documents, next_cursor = await service.list_documents(
        db, project_id, limit=limit, cursor=cursor
    )
    return Page(items=documents, next_cursor=next_cursor)


@router.get("/documents/{document_id}")
async def get_document(
    document_id: UUID,
    user: me.CurrentUser,
    db: deps.DbSession,
    version: Annotated[int | None, Query()] = None,
) -> schemas.DocumentDetail:
    """One document with its versions; `?version=` reads any stored text."""
    document = await db.get(SourceDocumentRow, document_id)
    if document is None or document.deleted_at is not None:
        raise not_found(messages.DOCUMENT_NOT_FOUND)
    await get_project_row(db, document.project_id, UUID(str(user.id)))
    return await service.document_detail(db, document_id, version_requested=version)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: UUID,
    user: me.CurrentUser,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)] = None,
) -> Response:
    """Soft delete (§5): the lists leave it, the versions stay readable."""
    document = await db.get(SourceDocumentRow, document_id)
    if document is None or document.deleted_at is not None:
        raise not_found(messages.DOCUMENT_NOT_FOUND)
    await get_project_row(db, document.project_id, UUID(str(user.id)))
    await service.delete_document(db, document_id)
    return Response(status_code=204)
