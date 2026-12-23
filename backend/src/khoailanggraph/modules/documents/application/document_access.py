"""The document that a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import OpenProject
    from khoailanggraph.modules.documents.domain.document import UploadedDocument
    from khoailanggraph.modules.documents.domain.repositories import DocumentReadRepository


class DocumentAccess:
    """Finds a live document in a project that the user may open."""

    def __init__(self, repository: DocumentReadRepository, open_project: OpenProject) -> None:
        self._repository = repository
        self._open_project = open_project

    async def open_document(self, document_id: UUID, user_id: UUID) -> UploadedDocument:
        """The live document, when the user may open its project; `404` otherwise."""
        document = await self._repository.by_id(document_id)
        if document is None or not document.is_live():
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        await self._open_project(document.project_id, user_id)
        return document
