"""Fakes of the ports of the documents module, kept in memory."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain.document import DocumentPage

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from khoailanggraph.modules.documents.domain.document import DocumentVersion, UploadedDocument


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self.documents: dict[UUID, UploadedDocument] = {}
        self.versions: list[DocumentVersion] = []

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        return self.documents.get(document_id)

    async def page_of_project(self, project_id: UUID, *, cursor: int, limit: int) -> DocumentPage:
        live = [document for document in self.documents.values() if document.is_live_in(project_id)]
        page = live[cursor : cursor + limit]
        more = cursor + limit < len(live)
        return DocumentPage(documents=page, next_cursor=cursor + limit if more else None)

    async def versions_of(self, document_id: UUID) -> Sequence[DocumentVersion]:
        return sorted(
            (stored for stored in self.versions if stored.document_id == document_id),
            key=lambda stored: stored.version,
        )

    async def add(self, document: UploadedDocument) -> None:
        self.documents[document.id] = document

    async def save(self, document: UploadedDocument) -> None:
        self.documents[document.id] = document

    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        stored = await self.versions_of(document_id)
        version = build(stored[-1].version + 1 if stored else 1)
        self.versions.append(version)
        document = self.documents[document_id]
        latest = max(document.latest_version, version.version)
        self.documents[document_id] = replace(document, latest_version=latest)
        return version


class FailingVersionRepository(InMemoryDocumentRepository):
    async def add_next_version(
        self, document_id: UUID, build: Callable[[int], DocumentVersion]
    ) -> DocumentVersion:
        raise RuntimeError(document_id)


class InMemoryFileStore:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, content: bytes) -> str:
        key = f"key-{len(self.files)}"
        self.files[key] = content
        return key

    async def delete(self, key: str) -> None:
        self.files.pop(key, None)
