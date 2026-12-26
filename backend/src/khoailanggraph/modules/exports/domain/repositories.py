"""What the exports need to keep and find their exports; the infrastructure implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.exports.domain.export import Export, ExportPage
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ExportReadRepository(Protocol):
    """The exports as they are read, in the transaction of the caller."""

    async def by_id(self, export_id: UUID) -> Export | None:
        """The export with this id; None when there is none."""
        ...

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> ExportPage:
        """The exports of a project, newest first, from the position `cursor`."""
        ...


class ExportWriteRepository(Protocol):
    """The exports as they are added, in the transaction of the caller."""

    async def add(self, export: Export) -> None:
        """Keep a new export."""
        ...
