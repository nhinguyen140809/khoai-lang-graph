"""What the export routes take from their request."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends
from khoailanggraph.features.exports.models import ExportRow

from khoailanggraph.features.exports import service
from khoailanggraph.platform.file_store import FileStore
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode


def export_files(settings: deps.CurrentSettings) -> FileStore:
    """Where the files of the exports are kept."""
    return FileStore(settings.storage.exports_dir)


ExportFiles = Annotated[FileStore, Depends(export_files)]


@raises(ErrorCode.NOT_FOUND)
async def owned_export(export_id: UUID, user: CurrentUser, db: deps.DbSession) -> ExportRow:
    """The export of the path in a project of the signed-in user; any other id answers 404."""
    return await service.get_export_row(db, export_id, UUID(str(user.id)))


# A type for a route that reads the row, a mark for one that only needs the check.
OwnedExport = Annotated[ExportRow, Depends(owned_export)]
OwnsExport = Depends(owned_export)
