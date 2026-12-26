"""What the export routes take from their request: the operations of the exports over the session
of the request, the export that a route names by its id, and the ports of the module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends, Request

from khoailanggraph.modules.artifacts.adapters import current_documents
from khoailanggraph.modules.exports.application.export_access import ExportAccess
from khoailanggraph.modules.exports.application.export_content_reader import ExportContentReader
from khoailanggraph.modules.exports.application.export_creation import ExportCreation
from khoailanggraph.modules.exports.application.export_file_writer import ExportFileWriter
from khoailanggraph.modules.exports.application.export_queries import ExportQueries
from khoailanggraph.modules.exports.application.export_request_rules import ExportRequestRules
from khoailanggraph.modules.exports.application.ports import (  # noqa: TC001 - the dataclass reads its annotations at run time
    ExportTemplates,
)
from khoailanggraph.modules.exports.domain.export import Export
from khoailanggraph.modules.exports.infrastructure.export_files import LocalExportFileStorage
from khoailanggraph.modules.exports.infrastructure.renderers import FileRenderers, KindLayouts
from khoailanggraph.modules.exports.infrastructure.repositories import SqlExportRepository
from khoailanggraph.modules.exports.infrastructure.sources import (
    ArtifactProjectDocuments,
    TraceLinkMatrices,
)
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.trace_links.adapters import build_traceability
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_of
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.trace_links import WorkflowLinkTypes
    from khoailanggraph.shared.settings import PlatformSettings


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportPorts:
    """The ports of the exports that the composition root fills: the export templates, the link
    types of the workflow in use, and the layouts of the kinds that the artifacts give."""

    export_templates: ExportTemplates
    link_types: WorkflowLinkTypes
    kind_layouts: KindLayouts


EXPORT_PORTS: AppKey[ExportPorts] = AppKey("export_ports")


def _file_storage(settings: PlatformSettings) -> LocalExportFileStorage:
    return LocalExportFileStorage(settings.storage.exports_dir)


def export_creation(
    request: Request, db: deps.DbSession, settings: deps.CurrentPlatformSettings
) -> ExportCreation:
    """Making the file of an export from the documents of the project, into the directory of the
    settings."""
    ports = state_of(request.app, EXPORT_PORTS)
    renderers = FileRenderers(ports.kind_layouts)
    return ExportCreation(
        SqlExportRepository(db),
        ExportRequestRules(ports.export_templates, renderers.formats),
        ExportContentReader(
            ArtifactProjectDocuments(current_documents(db)),
            TraceLinkMatrices(build_traceability(db, ports.link_types)),
        ),
        ExportFileWriter(renderers, _file_storage(settings)),
        clock=utcnow,
        new_id=new_id,
    )


def export_queries(db: deps.DbSession) -> ExportQueries:
    """Reading the exports of a project."""
    return ExportQueries(SqlExportRepository(db))


def export_access(db: deps.DbSession, settings: deps.CurrentPlatformSettings) -> ExportAccess:
    """Finding the export of a user and its file."""
    return ExportAccess(
        SqlExportRepository(db), _file_storage(settings), projects_facade(db).is_open_to
    )


ProjectExportCreation = Annotated[ExportCreation, Depends(export_creation)]
ProjectExportQueries = Annotated[ExportQueries, Depends(export_queries)]
UserExportAccess = Annotated[ExportAccess, Depends(export_access)]


@raises(ErrorCode.NOT_FOUND)
async def owned_export(export_id: UUID, user: CurrentUser, access: UserExportAccess) -> Export:
    """The export of the path in a project of the signed-in user; any other id answers 404."""
    return await access.open_export(export_id, user.id)


# A type for a route that reads the export.
OwnedExport = Annotated[Export, Depends(owned_export)]
