"""The adapters of the uploaded documents, for the infrastructure of the other modules and the
composition roots: the facades over the database session of the caller, awaited or not."""

from khoailanggraph.modules.documents.infrastructure.facade import (
    documents_facade,
    sync_documents_facade,
)

__all__ = [
    "documents_facade",
    "sync_documents_facade",
]
