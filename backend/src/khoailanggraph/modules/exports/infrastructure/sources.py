"""What an export reads of the other modules: the current documents of the artifacts and the
traceability matrix of the trace links, in the values of the exports."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.domain.statuses import ReviewStatus
from khoailanggraph.modules.exports.application.ports import (
    ProjectDocuments,
    TraceabilityMatrices,
)
from khoailanggraph.modules.exports.domain.export_content import (
    MatrixColumn,
    MatrixEntry,
    MatrixRow,
    SourceArtifact,
    SourceDocument,
    SourceItem,
    TraceabilityMatrix,
)
from khoailanggraph.modules.trace_links import matrix_view
from khoailanggraph.shared.types.aggregate_ids import ArtifactId

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.modules.artifacts import CurrentDocuments
    from khoailanggraph.modules.trace_links import Traceability
    from khoailanggraph.shared.types.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.workflow_kinds import ArtifactKind


def _source_artifact(entry: ArtifactEntry) -> SourceArtifact:
    return SourceArtifact(
        id=entry.id,
        kind=entry.kind,
        title=entry.title,
        summary=entry.summary,
        version=entry.version,
        content=entry.content,
    )


def _source_item(entry: ItemEntry) -> SourceItem:
    return SourceItem(
        id=entry.id,
        parent_id=entry.parent_id,
        key=entry.key,
        kind=entry.kind,
        content=entry.content,
        is_superseded=entry.review_status == ReviewStatus.SUPERSEDED,
    )


class ArtifactProjectDocuments(ProjectDocuments):
    """The documents of a project, read through the current documents of the artifacts."""

    def __init__(self, current_documents: CurrentDocuments) -> None:
        self._current_documents = current_documents

    async def of_kinds(
        self, project_id: ProjectId, kinds: Collection[ArtifactKind]
    ) -> list[SourceDocument]:
        """The live artifacts of the kinds, in creation order, each with its live items in
        outline order."""
        artifacts = await self._current_documents.live_artifacts_of_kinds(project_id, kinds)
        items = await self._current_documents.live_items_in_outline_order(
            [ArtifactId(UUID(artifact.id)) for artifact in artifacts]
        )
        return [
            SourceDocument(
                _source_artifact(artifact),
                tuple(_source_item(item) for item in items[artifact.id]),
            )
            for artifact in artifacts
        ]


class TraceLinkMatrices(TraceabilityMatrices):
    """The matrix of a project, read through the traceability of the trace links."""

    def __init__(self, traceability: Traceability) -> None:
        self._traceability = traceability

    async def of_project(self, project_id: ProjectId) -> TraceabilityMatrix:
        """The matrix of the project, with the key and the title of each item of a cell."""
        matrix = matrix_view(await self._traceability.matrix(project_id))
        return TraceabilityMatrix(
            columns=tuple(MatrixColumn(column.key, column.title) for column in matrix.columns),
            rows=tuple(
                MatrixRow(
                    {
                        key: tuple(MatrixEntry(entry.key, entry.title) for entry in entries)
                        for key, entries in row.cells.items()
                    }
                )
                for row in matrix.rows
            ),
        )
