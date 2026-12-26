"""Creating an export: the file of a template in a format, made from the current versions of the
documents of a project during the request."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain import messages
from khoailanggraph.modules.exports.domain.export import Export, IncludedArtifact
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.application.export_content_reader import (
        ExportContentReader,
    )
    from khoailanggraph.modules.exports.application.export_file_writer import ExportFileWriter
    from khoailanggraph.modules.exports.application.export_request_rules import (
        ExportRequestRules,
    )
    from khoailanggraph.modules.exports.domain.export_content import ExportContent
    from khoailanggraph.modules.exports.domain.repositories import ExportWriteRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportRequest:
    """What a user asks for: a template and a format, for a project that they may open. A project
    without a name yet has `project_name` None."""

    project_id: ProjectId
    project_name: str | None
    requested_by: UserId
    template: str
    format_name: str


class ExportCreation:
    """Makes and keeps the file of an export."""

    def __init__(  # noqa: PLR0913 - the parts of one operation, each a port or a step
        self,
        exports: ExportWriteRepository,
        rules: ExportRequestRules,
        content_reader: ExportContentReader,
        file_writer: ExportFileWriter,
        *,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._exports = exports
        self._rules = rules
        self._content_reader = content_reader
        self._file_writer = file_writer
        self._clock = clock
        self._new_id = new_id

    async def create(self, request: ExportRequest) -> Export:
        """The ready export, which keeps the exact versions of the artifacts its file holds.
        `validation_failed` for a template or format that the rules refuse, `invalid_state` when
        the project has no document of the template yet."""
        checked = self._rules.checked(request.template, request.format_name)
        project_name = request.project_name or messages.UNTITLED_PROJECT
        content = await self._content_reader.content_of(
            request.project_id, project_name, checked.template
        )
        if not content.documents:
            raise invalid_state(messages.NO_DOCUMENT_FOR_TEMPLATE)
        stored_file = await self._file_writer.write(
            checked.template.key, checked.export_format, content
        )
        export = Export.ready(
            export_id=self._new_id(),
            project_id=request.project_id,
            requested_by=request.requested_by,
            template=checked.template.key,
            export_format=checked.export_format,
            stored_file=stored_file,
            included_artifacts=_included_artifacts(content),
            now=self._clock(),
        )
        await self._exports.add(export)
        return export


def _included_artifacts(content: ExportContent) -> tuple[IncludedArtifact, ...]:
    return tuple(
        IncludedArtifact(
            artifact_id=document.artifact.id,
            kind=document.artifact.kind,
            title=document.artifact.title,
            version=document.artifact.version,
        )
        for document in content.documents
    )
