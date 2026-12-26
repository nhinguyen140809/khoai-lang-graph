"""Reading the documents of a project and their versions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.modules.documents.domain.document import DocumentWithVersions
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.documents.domain.document import DocumentPage
    from khoailanggraph.modules.documents.domain.repositories import DocumentReadRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class DocumentQueries:
    """The documents of a project, one page at a time, and one document with its versions."""

    def __init__(self, repository: DocumentReadRepository) -> None:
        self._repository = repository

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> DocumentPage:
        """The live documents of a project, newest first, from the position `cursor`."""
        return await self._repository.page_of_project(project_id, cursor=cursor, limit=limit)

    async def with_versions(
        self, document_id: UUID, version: int | None = None
    ) -> DocumentWithVersions:
        """A live document with all its versions, and the version asked for: the latest one when
        none is asked for. A missing document or version raises `not_found`."""
        document = await self._repository.by_id(document_id)
        if document is None or not document.is_live():
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        versions = await self._repository.versions_of(document_id)
        if not versions:
            raise not_found(messages.DOCUMENT_NOT_FOUND)
        wanted = versions[-1].version if version is None else version
        chosen = next((stored for stored in versions if stored.version == wanted), None)
        if chosen is None:
            raise not_found(messages.VERSION_NOT_FOUND.format(version=wanted))
        return DocumentWithVersions(document=document, versions=versions, chosen=chosen)
