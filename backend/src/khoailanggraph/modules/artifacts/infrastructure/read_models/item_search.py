"""The search of the items of a project, over the session of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.application.item_search import (
    ItemSearchCandidates,
    ProjectItemSearch,
)
from khoailanggraph.modules.artifacts.infrastructure.keyword_item_ranker import KeywordItemRanker
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import item_entry
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.modules.artifacts.domain.item_search import ItemSearchQuery
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class SqlItemSearchCandidates(ItemSearchCandidates):
    """Every live item of the kinds of the query, so that the ranker reads them all. A project
    holds a few hundred items, and the ranker also reads the changes that a step has not saved."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def candidate_items(
        self, project_id: ProjectId, query: ItemSearchQuery
    ) -> list[ItemEntry]:
        """The live items of the kinds of the query, by key."""
        statement = select(ArtifactItemRow).where(
            ArtifactItemRow.project_id == project_id, ArtifactItemRow.deleted_at.is_(None)
        )
        if query.kinds is not None:
            statement = statement.where(ArtifactItemRow.kind.in_(query.kinds))
        rows = await self._session.scalars(statement.order_by(ArtifactItemRow.key))
        return [item_entry(row) for row in rows]


def project_item_search(session: AsyncSession) -> ProjectItemSearch:
    """The search of the items of a project, read through the session of the caller."""
    return ProjectItemSearch(SqlItemSearchCandidates(session), KeywordItemRanker())
