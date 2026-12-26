"""An export of a project: a file made from the current versions of its documents, kept for
download, with the versions of the artifacts it holds."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.exports.domain.export_template import ExportTemplateKey
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
    from khoailanggraph.shared.types.user_id import UserId


class ExportFormat(StrEnum):
    """A format that a template of the workflow may list for its file."""

    MARKDOWN = "markdown"
    PDF = "pdf"
    DOCX = "docx"
    CSV = "csv"
    JSON = "json"


class ExportStatus(StrEnum):
    """Whether the file of an export is being made, ready or failed."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class IncludedArtifact:
    """An artifact at the version that an export holds."""

    artifact_id: ArtifactId
    kind: ArtifactKind
    title: str
    version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredFile:
    """A file kept in the store: the name it is downloaded as, its size and its key in the
    store."""

    file_name: str
    size_bytes: int
    storage_key: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Export:
    """A file made from the documents of a project for one template in one format.

    `file_name` is set from the request; `size_bytes` and `storage_key` once the file is stored.
    """

    id: UUID
    project_id: ProjectId
    requested_by: UserId
    template: ExportTemplateKey
    format: ExportFormat
    status: ExportStatus
    file_name: str
    size_bytes: int | None
    storage_key: str | None
    included_artifacts: tuple[IncludedArtifact, ...]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def ready(  # noqa: PLR0913 - the fields of a new export
        cls,
        *,
        export_id: UUID,
        project_id: ProjectId,
        requested_by: UserId,
        template: ExportTemplateKey,
        export_format: ExportFormat,
        stored_file: StoredFile,
        included_artifacts: tuple[IncludedArtifact, ...],
        now: datetime,
    ) -> Export:
        """An export whose file is made and stored."""
        return cls(
            id=export_id,
            project_id=project_id,
            requested_by=requested_by,
            template=template,
            format=export_format,
            status=ExportStatus.READY,
            file_name=stored_file.file_name,
            size_bytes=stored_file.size_bytes,
            storage_key=stored_file.storage_key,
            included_artifacts=included_artifacts,
            created_at=now,
            updated_at=now,
        )

    def is_ready(self) -> bool:
        """Whether its file is made and may be downloaded."""
        return self.status == ExportStatus.READY

    def ready_storage_key(self) -> str:
        """The key of its file in the store; `not_found` while the file is not ready or was never
        stored."""
        if not self.is_ready() or self.storage_key is None:
            raise not_found(messages.EXPORT_FILE_GONE)
        return self.storage_key


@dataclass(frozen=True, slots=True)
class ExportPage:
    """One page of the exports of a project, and where the next page starts; None after the last
    page."""

    exports: Sequence[Export]
    next_cursor: int | None
