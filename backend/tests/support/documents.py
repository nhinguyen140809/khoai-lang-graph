"""Fakes of the ports of the documents module, kept in memory."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.application.ports import DocumentFileStorage
from khoailanggraph.modules.documents.domain.document import DocumentPage
from khoailanggraph.modules.documents.domain.repositories import (
    DocumentReadRepository,
    DocumentWriteRepository,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from khoailanggraph.modules.documents.domain.document import DocumentVersion, UploadedDocument
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class InMemoryDocumentRepository(DocumentReadRepository, DocumentWriteRepository):
    def __init__(self) -> None:
        self.documents: dict[UUID, UploadedDocument] = {}
        self.versions: list[DocumentVersion] = []

    async def by_id(self, document_id: UUID) -> UploadedDocument | None:
        return self.documents.get(document_id)

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> DocumentPage:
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


class InMemoryDocumentFileStorage(DocumentFileStorage):
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, content: bytes) -> str:
        key = f"key-{len(self.files)}"
        self.files[key] = content
        return key

    async def delete(self, key: str) -> None:
        self.files.pop(key, None)


def pdf_of(pages: list[str]) -> bytes:
    """A PDF whose pages each show one line of text, in the base font Helvetica."""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids: list[int] = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>"
        )
        kids.append(len(objects))
    objects[1] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{kid} 0 R' for kid in kids)}] /Count {len(kids)} >>"
    )
    body = b"%PDF-1.4\n"
    offsets: list[int] = []
    for number, written in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{written}\nendobj\n".encode()
    table = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(
        f"{offset:010d} 00000 n \n" for offset in offsets
    )
    trailer = f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n"
    return body + (table + trailer).encode()
