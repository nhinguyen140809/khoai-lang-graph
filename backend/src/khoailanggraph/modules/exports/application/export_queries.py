"""Reading the exports of a project."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.domain.export import ExportPage
    from khoailanggraph.modules.exports.domain.repositories import ExportReadRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ExportQueries:
    """The lists of the exports."""

    def __init__(self, exports: ExportReadRepository) -> None:
        self._exports = exports

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> ExportPage:
        """The exports of a project, newest first."""
        return await self._exports.page_of_project(project_id, cursor=cursor, limit=limit)
