"""The shapes of the document responses, and the functions that turn a document into them."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.documents.domain.document import DocumentFormat, TextStatus
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

if TYPE_CHECKING:
    from khoailanggraph.modules.documents.domain.document import (
        DocumentVersion,
        DocumentWithVersions,
        UploadedDocument,
    )


class DocumentVersionResponse(BaseModel):
    """One stored version of a document."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    document_id: UUID
    version: int
    size_bytes: int
    # Whether the plain text of the version has been read: a file of a slow format is read after
    # the upload, and its text is empty until then.
    text_status: TextStatus
    created_at: datetime


class DocumentResponse(BaseModel):
    """An uploaded document of a project."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: ProjectId
    title: str
    filename: str
    format: DocumentFormat
    latest_version: int
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentResponse):
    """A document with its versions and `text`, the plain text that the server read from the
    version asked for."""

    versions: list[DocumentVersionResponse]
    text: str


def document_response(document: UploadedDocument) -> DocumentResponse:
    """The response of a document."""
    return DocumentResponse(
        id=document.id,
        project_id=document.project_id,
        title=document.title,
        filename=document.filename,
        format=document.format,
        latest_version=document.latest_version,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def _version_response(version: DocumentVersion) -> DocumentVersionResponse:
    return DocumentVersionResponse(
        id=version.id,
        document_id=version.document_id,
        version=version.version,
        size_bytes=version.content.size_bytes,
        text_status=version.content.text_status,
        created_at=version.created_at,
    )


def detail_response(found: DocumentWithVersions) -> DocumentDetailResponse:
    """The response of a document with its versions and the text of the chosen version."""
    return DocumentDetailResponse(
        **document_response(found.document).model_dump(),
        versions=[_version_response(version) for version in found.versions],
        text=found.chosen.content.text,
    )
