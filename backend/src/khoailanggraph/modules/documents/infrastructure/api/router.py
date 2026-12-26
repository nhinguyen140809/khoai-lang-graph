"""Document routes: upload, list, read, soft delete."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from khoailanggraph.modules.documents.application.documents import Upload
from khoailanggraph.modules.documents.infrastructure.api import schemas
from khoailanggraph.modules.documents.infrastructure.api.dependencies import (
    LimitedUploadReader,
    OwnedDocument,
    OwnsDocument,
    ProjectDocumentQueries,
    ProjectDocuments,
)
from khoailanggraph.modules.projects.adapters import OwnsProject
from khoailanggraph.shared.http.paths import path_to
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["documents"])


@router.post(
    "/projects/{project_id}/documents",
    status_code=HTTPStatus.CREATED,
    response_model=schemas.DocumentDetailResponse,
    dependencies=[OwnsProject],
)
@raises(ErrorCode.TOO_LARGE, ErrorCode.UNSUPPORTED_FORMAT)
async def upload_document(
    project_id: ProjectId,
    request: Request,
    documents: ProjectDocuments,
    queries: ProjectDocumentQueries,
    upload_reader: LimitedUploadReader,
    file: UploadFile,
    title: Annotated[str | None, Form()] = None,
    first_version_id: Annotated[UUID | None, Form()] = None,
) -> JSONResponse:
    """Upload one source document.

    The bytes land on the configured store; the response carries the parsed
    metadata and the server-extracted text, never the raw bytes, with a
    `Location` header on the created document.
    """
    payload = await upload_reader.read(file)
    upload = Upload(
        filename=file.filename,
        payload=payload,
        title=title,
        document_id=first_version_id,
    )
    version = await documents.upload(project_id, upload)
    detail = schemas.detail_response(
        await queries.with_versions(version.document_id, version.version)
    )
    return JSONResponse(
        status_code=HTTPStatus.CREATED,
        content=detail.model_dump(mode="json"),
        headers={"Location": path_to(request, get_document, document_id=detail.id)},
    )


@router.get("/projects/{project_id}/documents", dependencies=[OwnsProject])
async def list_documents(
    project_id: ProjectId,
    queries: ProjectDocumentQueries,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.DocumentResponse]:
    """The documents of the project, newest first, one page at a time."""
    page = await queries.page_of_project(project_id, cursor=cursor, limit=limit)
    return Page.by_position(
        items=[schemas.document_response(document) for document in page.documents],
        next_position=page.next_cursor,
    )


@router.get("/documents/{document_id}", dependencies=[OwnsDocument])
async def get_document(
    document_id: UUID,
    queries: ProjectDocumentQueries,
    version: Annotated[int | None, Query()] = None,
) -> schemas.DocumentDetailResponse:
    """One document with its versions; `?version=` reads any stored text."""
    return schemas.detail_response(await queries.with_versions(document_id, version))


@router.delete("/documents/{document_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_document(document: OwnedDocument, documents: ProjectDocuments) -> Response:
    """Soft delete: the lists leave it, the versions stay readable."""
    await documents.delete(document)
    return Response(status_code=HTTPStatus.NO_CONTENT)
