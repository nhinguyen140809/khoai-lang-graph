"""The items of the documents of a project, as the projects count them."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow
from khoailanggraph.modules.projects import ItemCounts

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class SqlItemCounts(ItemCounts):
    """The items in the `artifact_items` table, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def live_item_counts(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, dict[str, int]]:
        """How many items of each kind each project holds, the deleted ones left out; a kind
        without items, and a project without any, is missing."""
        statement = (
            select(ArtifactItemRow.project_id, ArtifactItemRow.kind, func.count())
            .where(
                ArtifactItemRow.project_id.in_(project_ids), ArtifactItemRow.deleted_at.is_(None)
            )
            .group_by(ArtifactItemRow.project_id, ArtifactItemRow.kind)
        )
        counts: dict[ProjectId, dict[str, int]] = defaultdict(dict)
        for project_id, kind, count in (await self._db.execute(statement)).all():
            counts[project_id][kind] = int(count)
        return dict(counts)
