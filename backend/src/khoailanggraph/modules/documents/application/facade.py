"""What other modules may ask of the documents. Every operation delegates to a use case or a
repository, and answers with the frozen values of this file or `DocumentText`, never with a
document itself, so that the other modules depend on what the documents publish, not on their
model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.documents.application.document_queries import DocumentQueries
    from khoailanggraph.modules.documents.domain.document import (
        DocumentFormat,
        DocumentText,
        UploadedDocument,
    )
    from khoailanggraph.modules.documents.domain.repositories import DocumentTextRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadedDocumentSummary:
    """What another module may know of an uploaded document."""

    id: UUID
    title: str
    filename: str
    format: DocumentFormat
    latest_version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentSummaryPage:
    """One page of the summaries of the documents of a project, and where the next page starts;
    None after the last page."""

    summaries: Sequence[UploadedDocumentSummary]
    next_cursor: int | None


def _summary_of(document: UploadedDocument) -> UploadedDocumentSummary:
    return UploadedDocumentSummary(
        id=document.id,
        title=document.title,
        filename=document.filename,
        format=document.format,
        latest_version=document.latest_version,
    )


class DocumentsFacade:
    """The public API of the documents: the documents of a project, one page at a time."""

    def __init__(self, queries: DocumentQueries) -> None:
        self._queries = queries

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> DocumentSummaryPage:
        """The summaries of the live documents of a project, newest first, from the position
        `cursor`."""
        page = await self._queries.page_of_project(project_id, cursor=cursor, limit=limit)
        return DocumentSummaryPage(
            summaries=[_summary_of(document) for document in page.documents],
            next_cursor=page.next_cursor,
        )


class SyncDocumentsFacade:
    """The public API of the documents for a caller that does not await: the latest text of each
    live document of a project."""

    def __init__(self, repository: DocumentTextRepository) -> None:
        self._repository = repository

    def latest_texts_of_project(self, project_id: ProjectId) -> Sequence[DocumentText]:
        """The latest text of each live document of a project, newest document first."""
        return self._repository.latest_texts_of_project(project_id)
