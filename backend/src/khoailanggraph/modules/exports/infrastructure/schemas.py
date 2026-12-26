"""The request and response shapes of the export routes, and the mapping from an export."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.exports.domain.export import ExportFormat, ExportStatus
from khoailanggraph.shared.http.responses.serialization import IsoDatetime
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from khoailanggraph.modules.exports.domain.export import Export


class IncludedArtifactResponse(BaseModel):
    """An artifact at the version that an export holds."""

    artifact_id: str
    kind: ArtifactKind
    title: str
    version: int


class ExportResponse(BaseModel):
    """A file made from the documents of a project; a ready one carries the address of its
    file."""

    id: str
    project_id: str
    template: str
    format: ExportFormat
    status: ExportStatus
    file_name: str
    size_bytes: int | None
    download_url: str | None
    requested_by: str
    included_artifacts: list[IncludedArtifactResponse]
    created_at: IsoDatetime

    @classmethod
    def of(cls, export: Export, file_url: Callable[[UUID], str]) -> ExportResponse:
        """The export as the client reads it; `file_url` gives the address of the file of an
        export from its id."""
        return cls(
            id=str(export.id),
            project_id=str(export.project_id),
            template=export.template,
            format=export.format,
            status=export.status,
            file_name=export.file_name,
            size_bytes=export.size_bytes,
            download_url=file_url(export.id) if export.is_ready() else None,
            requested_by=str(export.requested_by),
            included_artifacts=[
                IncludedArtifactResponse(
                    artifact_id=str(included.artifact_id),
                    kind=included.kind,
                    title=included.title,
                    version=included.version,
                )
                for included in export.included_artifacts
            ],
            created_at=export.created_at,
        )


class ExportBody(BaseModel):
    """POST /projects/{id}/exports: a template of the workflow and one of its formats. Both stay
    text, so that a value that the workflow does not list answers with its own message."""

    model_config = ConfigDict(extra="forbid")

    template: str
    format: str
