"""What the document routes take from their request."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends

from khoailanggraph.features.documents import messages
from khoailanggraph.features.documents.models import SourceDocumentRow
from khoailanggraph.features.documents.uploads import DocumentUploads
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.platform.file_store import FileStore
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode, not_found


def document_uploads(db: deps.DbSession, settings: deps.CurrentSettings) -> DocumentUploads:
    """The uploads into the directory and up to the limits of the settings."""
    storage = settings.storage
    return DocumentUploads(
        db,
        FileStore(storage.documents_dir),
        max_size=storage.max_upload_size,
        max_chars=storage.max_document_chars,
    )


Uploads = Annotated[DocumentUploads, Depends(document_uploads)]


@raises(ErrorCode.NOT_FOUND)
async def owned_document(
    document_id: UUID, user: CurrentUser, db: deps.DbSession
) -> SourceDocumentRow:
    """The live document of the path in a project of the signed-in user; any other id answers
    404."""
    document = await db.get(SourceDocumentRow, document_id)
    if document is None or document.deleted_at is not None:
        raise not_found(messages.DOCUMENT_NOT_FOUND)
    await projects_facade(db).open_project(document.project_id, user.id)
    return document


# A type for a route that reads the row, a mark for one that only needs the check.
OwnedDocument = Annotated[SourceDocumentRow, Depends(owned_document)]
OwnsDocument = Depends(owned_document)
