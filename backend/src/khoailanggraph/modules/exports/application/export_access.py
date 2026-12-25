"""Which exports a user may reach: those of the projects they may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from khoailanggraph.modules.exports.application.ports import (
        ExportFileStorage,
        ProjectAccessCheck,
    )
    from khoailanggraph.modules.exports.domain.export import Export
    from khoailanggraph.modules.exports.domain.repositories import ExportReadRepository
    from khoailanggraph.shared.types.aggregate_ids import UserId


class ExportAccess:
    """Finds an export for a user and, once ready, its file."""

    def __init__(
        self,
        exports: ExportReadRepository,
        files: ExportFileStorage,
        can_open_project: ProjectAccessCheck,
    ) -> None:
        self._exports = exports
        self._files = files
        self._can_open_project = can_open_project

    async def open_export(self, export_id: UUID, user_id: UserId) -> Export:
        """The export, when it is in a project that the user may open; any other id answers
        `not_found`, so that it never tells whether the export exists."""
        export = await self._exports.by_id(export_id)
        if export is None or not await self._can_open_project(export.project_id, user_id):
            raise not_found(messages.EXPORT_NOT_FOUND)
        return export

    def file_of(self, export: Export) -> Path:
        """Where the file of a ready export is; `not_found` when it is not ready or is gone from the
        store."""
        path = self._files.path_of(export.ready_storage_key())
        if path is None:
            raise not_found(messages.EXPORT_FILE_GONE)
        return path
