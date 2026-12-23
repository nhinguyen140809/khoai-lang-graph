"""The uploaded documents of a project: the files that a user uploads to it, each kept in versions
with the plain text read from it. Other modules read them through the facade
(`SyncDocumentsFacade` for a caller that does not await), which answers with summaries and texts,
never with the documents themselves."""

from khoailanggraph.modules.documents.application.facade import (
    DocumentsFacade,
    DocumentSummaryPage,
    SyncDocumentsFacade,
    UploadedDocumentSummary,
)
from khoailanggraph.modules.documents.domain.document import DocumentFormat, DocumentText
from khoailanggraph.modules.documents.infrastructure.facade import (
    documents_facade,
    sync_documents_facade,
)

__all__ = [
    "DocumentFormat",
    "DocumentSummaryPage",
    "DocumentText",
    "DocumentsFacade",
    "SyncDocumentsFacade",
    "UploadedDocumentSummary",
    "documents_facade",
    "sync_documents_facade",
]
