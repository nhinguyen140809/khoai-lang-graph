"""What the exports need from outside the module; the infrastructure, another module or the
composition root gives each of them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.exports.domain.export_template import ExportTemplate, ExportTemplateKey
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    from khoailanggraph.modules.exports.domain.export import ExportFormat
    from khoailanggraph.modules.exports.domain.export_content import (
        ExportContent,
        SourceDocument,
        TraceabilityMatrix,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
    from khoailanggraph.shared.types.user_id import UserId

# The export templates of the workflow definition in use, by their key.
type ExportTemplates = Callable[[], Mapping[ExportTemplateKey, ExportTemplate]]

# The check of whether a user, the second argument, may open a project, the first one.
type ProjectAccessCheck = Callable[[ProjectId, UserId], Awaitable[bool]]


class ProjectDocuments(Protocol):
    """The documents of a project at their current versions."""

    async def of_kinds(
        self, project_id: ProjectId, kinds: Collection[ArtifactKind]
    ) -> list[SourceDocument]:
        """The live artifacts of the project whose kind is one of `kinds`, in creation order, each
        with its live items in outline order."""
        ...


class TraceabilityMatrices(Protocol):
    """The traceability matrix of a project, from its current trace links."""

    async def of_project(self, project_id: ProjectId) -> TraceabilityMatrix:
        """The matrix of the project."""
        ...


class ExportRenderers(Protocol):
    """Make the file of the content of an export in a format: one renderer for each format."""

    # The formats that can be made; a template may list others, which are refused.
    formats: frozenset[ExportFormat]

    def render(self, export_format: ExportFormat, content: ExportContent) -> bytes:
        """The file of the content in the format."""
        ...

    def file_extension(self, export_format: ExportFormat) -> str:
        """The extension of the file name of the format, without its dot."""
        ...


class ExportFileStorage(Protocol):
    """Where the files of the exports are kept, each under a key that the store gives."""

    async def save(self, content: bytes) -> str:
        """Keep the bytes and return their key."""
        ...

    def path_of(self, key: str) -> Path | None:
        """Where the file of the key is; None when it is gone."""
        ...

    async def delete(self, key: str) -> None:
        """Drop the file of the key; a file that is gone already is no error."""
        ...
