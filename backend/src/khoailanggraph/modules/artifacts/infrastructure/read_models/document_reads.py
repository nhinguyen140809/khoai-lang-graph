"""The live artifacts and their items at their current versions, read with the session of the
caller, for the modules that read whole documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.application.current_documents import CurrentDocuments
from khoailanggraph.modules.artifacts.infrastructure.outline import outline_in_order
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import (
    artifact_entry,
    item_entry,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


class SqlCurrentDocuments(CurrentDocuments):
    """The live artifacts and items, in two queries whatever their number."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def live_artifacts_of_kinds(
        self, project_id: ProjectId, kinds: Collection[ArtifactKind]
    ) -> list[ArtifactEntry]:
        """The live artifacts of a project whose kind is one of `kinds`, in creation order."""
        rows = await self._session.scalars(
            select(ArtifactRow)
            .where(
                ArtifactRow.project_id == project_id,
                ArtifactRow.deleted_at.is_(None),
                ArtifactRow.kind.in_(list(kinds)),
            )
            .order_by(ArtifactRow.created_at, ArtifactRow.id)
        )
        return [artifact_entry(row) for row in rows]

    async def live_items_in_outline_order(
        self, artifact_ids: Collection[ArtifactId]
    ) -> dict[ArtifactId, list[ItemEntry]]:
        """The live items of each artifact, by the id of the artifact, in outline order."""
        rows = await self._session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.artifact_id.in_(list(artifact_ids)),
                ArtifactItemRow.deleted_at.is_(None),
            )
        )
        rows_by_artifact: dict[ArtifactId, list[ArtifactItemRow]] = {
            artifact_id: [] for artifact_id in artifact_ids
        }
        for row in rows:
            rows_by_artifact[row.artifact_id].append(row)
        return {
            artifact_id: [item_entry(row) for row in outline_in_order(artifact_rows)]
            for artifact_id, artifact_rows in rows_by_artifact.items()
        }


def current_documents(session: AsyncSession) -> CurrentDocuments:
    """The live artifacts and their items, read through the session of the caller."""
    return SqlCurrentDocuments(session)
