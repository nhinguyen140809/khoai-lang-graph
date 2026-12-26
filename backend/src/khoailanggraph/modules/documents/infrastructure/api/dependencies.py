"""What the document routes take from their request: the operations of the documents over the
database session of the request, and the document that a route names by its id."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends

from khoailanggraph.modules.documents.application.document_access import DocumentAccess
from khoailanggraph.modules.documents.application.document_queries import DocumentQueries
from khoailanggraph.modules.documents.application.documents import Documents
from khoailanggraph.modules.documents.application.text_reading import TextReading
from khoailanggraph.modules.documents.domain.document import UploadedDocument
from khoailanggraph.modules.documents.infrastructure.api.upload_reading import UploadReader
from khoailanggraph.modules.documents.infrastructure.document_files import LocalDocumentFileStorage
from khoailanggraph.modules.documents.infrastructure.extraction.text_extraction import (
    extractors_by_format,
)
from khoailanggraph.modules.documents.infrastructure.repositories import SqlDocumentRepository
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode


def project_documents(db: deps.DbSession, settings: deps.CurrentPlatformSettings) -> Documents:
    """Uploading and deleting documents, into the directory and up to the limits of the
    settings."""
    storage = settings.storage
    return Documents(
        SqlDocumentRepository(db),
        files=LocalDocumentFileStorage(storage.documents_dir),
        texts=TextReading(
            extractors_by_format(storage.max_unpacked_size), storage.max_document_chars
        ),
        clock=utcnow,
        new_id=new_id,
    )


def upload_reader(settings: deps.CurrentPlatformSettings) -> UploadReader:
    """Reading an upload up to the largest size of the settings."""
    return UploadReader(settings.storage.max_upload_size)


def document_queries(db: deps.DbSession) -> DocumentQueries:
    """Reading the documents and their versions."""
    return DocumentQueries(SqlDocumentRepository(db))


@raises(ErrorCode.NOT_FOUND)
async def owned_document(
    document_id: UUID, user: CurrentUser, db: deps.DbSession
) -> UploadedDocument:
    """The live document of the path in a project of the signed-in user; any other id answers
    404."""
    access = DocumentAccess(SqlDocumentRepository(db), projects_facade(db).is_open_to)
    return await access.open_document(document_id, user.id)


ProjectDocuments = Annotated[Documents, Depends(project_documents)]
LimitedUploadReader = Annotated[UploadReader, Depends(upload_reader)]
ProjectDocumentQueries = Annotated[DocumentQueries, Depends(document_queries)]
# A type for a route that reads the document, a mark for one that only needs the check.
OwnedDocument = Annotated[UploadedDocument, Depends(owned_document)]
OwnsDocument = Depends(owned_document)
