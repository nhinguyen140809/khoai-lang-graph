"""The document that a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.documents.application.ports import ProjectAccessCheck
    from khoailanggraph.modules.documents.domain.document import UploadedDocument
    from khoailanggraph.modules.documents.domain.repositories import DocumentReadRepository
    from khoailanggraph.shared.types.aggregate_ids import UserId


class DocumentAccess:
    """Finds a live document in a project that the user may open."""

    def __init__(
        self, repository: DocumentReadRepository, can_open_project: ProjectAccessCheck
    ) -> None:
        self._repository = repository
        self._can_open_project = can_open_project

    async def open_document(self, document_id: UUID, user_id: UserId) -> UploadedDocument:
        """The live document, when the user may open its project; `not_found` otherwise, with the
        same message for a document of a project that the user may not open as for an unknown id."""
        document = await self._repository.by_id(document_id)
        if document is None or not document.is_live():
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        if not await self._can_open_project(document.project_id, user_id):
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        return document
