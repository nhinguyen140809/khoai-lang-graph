"""What the file of an export is made from: the documents of the project that the template takes
and, for a template that shows it, the traceability matrix."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain.export_content import ExportContent, ExportDocument

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.application.ports import (
        ProjectDocuments,
        TraceabilityMatrices,
    )
    from khoailanggraph.modules.exports.domain.export_template import ExportTemplate
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ExportContentReader:
    """Reads the content of the file of a template from the current documents of a project."""

    def __init__(self, documents: ProjectDocuments, matrices: TraceabilityMatrices) -> None:
        self._documents = documents
        self._matrices = matrices

    async def content_of(
        self, project_id: ProjectId, project_name: str, template: ExportTemplate
    ) -> ExportContent:
        """The documents of the template, without their superseded items, and the matrix when
        the template shows it."""
        sources = await self._documents.of_kinds(project_id, template.artifact_kinds)
        matrix = (
            await self._matrices.of_project(project_id)
            if template.shows_traceability_matrix
            else None
        )
        return ExportContent(
            project_name=project_name,
            template_title=template.title,
            documents=tuple(ExportDocument.of(source) for source in sources),
            matrix=matrix,
        )
