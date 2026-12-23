"""The facades of the documents over the database session of the caller, so that their reads join
the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.application.document_queries import DocumentQueries
from khoailanggraph.modules.documents.application.facade import (
    DocumentsFacade,
    SyncDocumentsFacade,
)
from khoailanggraph.modules.documents.infrastructure.repositories import (
    SqlDocumentRepository,
    SyncSqlDocumentRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


def documents_facade(db: AsyncSession) -> DocumentsFacade:
    """The facade of the documents that reads with the session `db`."""
    return DocumentsFacade(DocumentQueries(SqlDocumentRepository(db)))


def sync_documents_facade(db: Session) -> SyncDocumentsFacade:
    """The facade of the documents for a caller that does not await, over the session `db`."""
    return SyncDocumentsFacade(SyncSqlDocumentRepository(db))
