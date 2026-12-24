"""The document that a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import IsProjectOpen
    from khoailanggraph.modules.documents.domain.document import UploadedDocument
    from khoailanggraph.modules.documents.domain.repositories import DocumentReadRepository


class DocumentAccess:
    """Finds a live document in a project that the user may open."""

    def __init__(self, repository: DocumentReadRepository, is_project_open: IsProjectOpen) -> None:
        self._repository = repository
        self._is_project_open = is_project_open

    async def open_document(self, document_id: UUID, user_id: UUID) -> UploadedDocument:
        """The live document, when the user may open its project; `not_found` otherwise, with the
        same message for a document of a project that the user may not open as for an unknown id."""
        document = await self._repository.by_id(document_id)
        if document is None or not document.is_live():
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        if not await self._is_project_open(document.project_id, user_id):
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        return document
