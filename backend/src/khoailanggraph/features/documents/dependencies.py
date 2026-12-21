"""What the document routes take from their request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from khoailanggraph.features.documents.uploads import DocumentUploads
from khoailanggraph.platform.file_store import FileStore
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time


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
