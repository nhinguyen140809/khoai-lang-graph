"""What the documents need to keep and find their documents and versions; the infrastructure
implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from khoailanggraph.modules.documents.domain.document import (
        DocumentPage,
        DocumentText,
        DocumentVersion,
        UploadedDocument,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class DocumentReadRepository(Protocol):
    """The documents and their versions as they are read, in the transaction of the caller."""

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        """The document with this id, deleted or not; None when there is none."""
        ...

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> DocumentPage:
        """The live documents of a project, newest first, from the position `cursor`."""
        ...

    async def versions_of(self, document_id: UUID) -> Sequence[DocumentVersion]:
        """The versions of a document, oldest first."""
        ...


class DocumentWriteRepository(Protocol):
    """The documents and their versions as they are added and changed, in the transaction of the
    caller."""

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        """The document with this id, deleted or not; None when there is none."""
        ...

    async def add(self, document: UploadedDocument) -> None:
        """Keep a new document."""
        ...

    async def save(self, document: UploadedDocument) -> None:
        """Keep the changes of a document."""
        ...

    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        """Keep the version that `build` makes for the number after the last stored one, and make
        it the latest version of the document unless a higher one is already there. Another upload
        of the same document at the same time takes the number after it."""
        ...


class QueuedTextRepository(Protocol):
    """The versions whose text is read after the upload, for a caller that does not await."""

    def by_id(self, document_id: UUID) -> UploadedDocument | None:
        """The document with this id, deleted or not; None when there is none."""
        ...

    def version_by_id(self, version_id: UUID) -> DocumentVersion | None:
        """The version with this id; None when there is none."""
        ...

    def save_version(self, version: DocumentVersion) -> None:
        """Keep the text that was read for a version, and whether it was read."""
        ...


class DocumentTextRepository(Protocol):
    """The texts of the documents, for a caller that does not await."""

    def latest_texts_of_project(self, project_id: ProjectId) -> Sequence[DocumentText]:
        """The latest text of each live document of a project whose text has been read, newest
        document first."""
        ...
