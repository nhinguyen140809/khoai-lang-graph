"""The live documents and items of a project as entries, read with the session of a request."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.artifacts.application.project_artifact_reads import (
    OutlinedItem,
    ProjectArtifactReads,
)
from khoailanggraph.modules.artifacts.infrastructure.outline import outline_in_order, outline_of
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import (
    artifact_entry,
    item_entry,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.shared.database.paging import page_of
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


class SqlProjectArtifactReads(ProjectArtifactReads):
    """The live documents and items, read through the session of the caller."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def newest_artifact_of_kind(
        self, project_id: ProjectId, kind: ArtifactKind
    ) -> ArtifactEntry | None:
        """See the port."""
        row = await self._session.scalar(
            select(ArtifactRow)
            .where(
                ArtifactRow.project_id == project_id,
                ArtifactRow.kind == kind,
                ArtifactRow.deleted_at.is_(None),
            )
            .order_by(ArtifactRow.created_at.desc(), ArtifactRow.version.desc())
            .limit(1)
        )
        return None if row is None else artifact_entry(row)

    async def artifact_in_project(
        self, project_id: ProjectId, artifact_id: ArtifactId
    ) -> ArtifactEntry | None:
        """See the port."""
        row = await self._session.scalar(
            select(ArtifactRow).where(
                ArtifactRow.id == artifact_id,
                ArtifactRow.project_id == project_id,
                ArtifactRow.deleted_at.is_(None),
            )
        )
        return None if row is None else artifact_entry(row)

    async def artifacts_of_project(
        self, project_id: ProjectId, *, limit: int
    ) -> list[ArtifactEntry]:
        """See the port."""
        rows = await self._session.scalars(
            select(ArtifactRow)
            .where(ArtifactRow.project_id == project_id, ArtifactRow.deleted_at.is_(None))
            .order_by(ArtifactRow.created_at, ArtifactRow.id)
            .limit(limit)
        )
        return [artifact_entry(row) for row in rows]

    async def outline_page(
        self, artifact_id: ArtifactId, *, cursor: int, limit: int
    ) -> tuple[list[OutlinedItem], int | None]:
        """See the port."""
        rows = list(
            await self._session.scalars(
                select(ArtifactItemRow).where(
                    ArtifactItemRow.artifact_id == artifact_id,
                    ArtifactItemRow.deleted_at.is_(None),
                )
            )
        )
        numbering = outline_of(rows)
        outlined = [
            OutlinedItem(
                outline_number=numbering.get(row.id, (str(row.position), 1))[0],
                item=item_entry(row),
            )
            for row in outline_in_order(rows)
        ]
        return page_of(outlined, cursor=cursor, limit=limit)

    async def item_by_key(self, project_id: ProjectId, key: str) -> ItemEntry | None:
        """See the port."""
        row = await self._session.scalar(
            select(ArtifactItemRow)
            .where(
                ArtifactItemRow.project_id == project_id,
                ArtifactItemRow.key == key,
                ArtifactItemRow.deleted_at.is_(None),
            )
            .order_by(ArtifactItemRow.updated_at.desc())
            .limit(1)
        )
        return None if row is None else item_entry(row)

    async def item_in_project(self, project_id: ProjectId, item_id: ItemId) -> ItemEntry | None:
        """See the port."""
        row = await self._session.scalar(
            select(ArtifactItemRow).where(
                ArtifactItemRow.id == item_id,
                ArtifactItemRow.project_id == project_id,
                ArtifactItemRow.deleted_at.is_(None),
            )
        )
        return None if row is None else item_entry(row)

    async def recently_changed_items(
        self, project_id: ProjectId, *, limit: int, kinds: Collection[ItemKind] | None = None
    ) -> list[ItemEntry]:
        """See the port."""
        statement = select(ArtifactItemRow).where(
            ArtifactItemRow.project_id == project_id, ArtifactItemRow.deleted_at.is_(None)
        )
        if kinds is not None:
            statement = statement.where(ArtifactItemRow.kind.in_(kinds))
        rows = await self._session.scalars(
            statement.order_by(ArtifactItemRow.updated_at.desc()).limit(limit)
        )
        return [item_entry(row) for row in rows]

    async def item_counts_by_kind(self, project_id: ProjectId) -> dict[ItemKind, int]:
        """See the port."""
        counted = await self._session.execute(
            select(ArtifactItemRow.kind, func.count())
            .where(ArtifactItemRow.project_id == project_id, ArtifactItemRow.deleted_at.is_(None))
            .group_by(ArtifactItemRow.kind)
        )
        return {ItemKind(kind): int(count) for kind, count in counted}


def project_artifact_reads(session: AsyncSession) -> ProjectArtifactReads:
    """The live documents and items of the projects, read through the session of the caller."""
    return SqlProjectArtifactReads(session)
