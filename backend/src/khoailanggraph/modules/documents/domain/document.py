"""A source document of a project and its versions: the files that a user uploads as input for
the research of the project. A document keeps its title and its latest version number; every
upload adds a version, and a version never changes."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain import messages
from khoailanggraph.shared.entities.soft_deletion import SoftDeletable
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

# What separates the name of a file from its extension.
_EXTENSION_SEPARATOR = "."
# The name that a file uploaded without one is kept under; its extension makes it read as plain
# text.
UNNAMED_FILE = "untitled.txt"


class DocumentFormat(StrEnum):
    """A kind of file that a document may be, named by the extension of the file."""

    TXT = "txt"
    MD = "md"
    HTML = "html"
    JSON = "json"
    PDF = "pdf"
    DOCX = "docx"

    @classmethod
    def of_filename(cls, filename: str) -> DocumentFormat | None:
        """The format that the extension of the file names; None for any other extension."""
        extension = extension_of(filename)
        return cls(extension) if extension in cls._value2member_map_ else None


def given_title(title: str | None) -> str | None:
    """The title that an upload gives, or None when it gives none or only blank space."""
    return title if title is not None and title.strip() else None


def extension_of(filename: str) -> str:
    """The extension of the file, in lower case; empty when it has none."""
    if _EXTENSION_SEPARATOR not in filename:
        return ""
    return filename.rsplit(_EXTENSION_SEPARATOR, 1)[-1].casefold()


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadedDocument(SoftDeletable):
    """A document of a project: its title, the file it came from, and its latest version. It
    cannot be changed: a change makes a new value, which the repository keeps."""

    id: UUID
    project_id: ProjectId
    title: str
    filename: str
    format: DocumentFormat
    latest_version: int
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None

    def is_live(self) -> bool:
        """Whether the document is not deleted."""
        return not self.is_deleted()

    def is_live_in(self, project_id: ProjectId) -> bool:
        """Whether the document is not deleted and is a document of the project."""
        return self.is_live() and self.project_id == project_id

    def accepts_version_of(self, document_format: DocumentFormat) -> bool:
        """Whether a file of the format may be a new version: every version of a document has the
        format of its first file."""
        return document_format == self.format

    def after_new_version(self, title: str | None, now: datetime) -> UploadedDocument:
        """The document after a new version is uploaded, under a new title when one is given. A
        deleted document takes no version and reads like a missing one."""
        self.check_not_deleted(messages.DOCUMENT_NOT_FOUND)
        new_title = given_title(title)
        return replace(self, title=self.title if new_title is None else new_title, updated_at=now)

    def deleted(self, now: datetime) -> UploadedDocument:
        """The document left out of the lists; its versions stay stored. A deleted document
        reads like a missing one, so it cannot be deleted again."""
        self.check_not_deleted(messages.DOCUMENT_NOT_FOUND)
        return replace(self, deleted_at=now)


class TextStatus(StrEnum):
    """Whether the plain text of a version has been read."""

    # Read; the text is the one of the file.
    READY = "ready"
    # To be read after the upload; the text is empty until then.
    PENDING = "pending"
    # Could not be read after the upload; the text stays empty.
    FAILED = "failed"


@dataclass(frozen=True, slots=True, kw_only=True)
class VersionContent:
    """What one upload stores: its size, the plain text read from it and whether it was read,
    and the key of its bytes in the file storage, which no response shows."""

    size_bytes: int
    text: str
    storage_key: str
    text_status: TextStatus = TextStatus.READY


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentVersion:
    """One stored version of a document, numbered from 1 in the order of the uploads."""

    id: UUID
    document_id: UUID
    version: int
    content: VersionContent
    created_at: datetime

    def is_text_pending(self) -> bool:
        """Whether the text of the version is still to be read."""
        return self.content.text_status is TextStatus.PENDING

    def with_text(self, text: str) -> DocumentVersion:
        """The version once its text has been read; only a pending text is read."""
        self._check_text_pending()
        content = replace(self.content, text=text, text_status=TextStatus.READY)
        return replace(self, content=content)

    def without_text(self) -> DocumentVersion:
        """The version whose text could not be read; only a pending text fails."""
        self._check_text_pending()
        content = replace(self.content, text="", text_status=TextStatus.FAILED)
        return replace(self, content=content)

    def _check_text_pending(self) -> None:
        if not self.is_text_pending():
            raise invalid_state(messages.TEXT_READ_ALREADY)


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentWithVersions:
    """A document, all its versions in order, and the version that was asked for."""

    document: UploadedDocument
    versions: Sequence[DocumentVersion]
    chosen: DocumentVersion


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentPage:
    """One page of the documents of a project, and where the next page starts; None after the
    last page."""

    documents: Sequence[UploadedDocument]
    next_cursor: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentText:
    """The latest text of a live document, with the title and the file name of the document."""

    title: str
    filename: str
    text: str
