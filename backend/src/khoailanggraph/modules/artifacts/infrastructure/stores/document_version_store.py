"""The artifacts and the items of a project with their stored versions, read and written through a
synchronous session, in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.modules.artifacts.application.document_versions import (
    DocumentVersions,
    DocumentVersionUnit,
)
from khoailanggraph.modules.artifacts.application.ports import DocumentVersionStore
from khoailanggraph.modules.artifacts.application.user_document_changes import (
    UserDocumentChanges,
)
from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import (
    ArtifactVersionContent,
    ItemVersionContent,
    StoredArtifactVersion,
    VersionedArtifact,
    VersionedItem,
)
from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure.stores.revision_snapshots import (
    artifact_snapshot,
    item_snapshot,
    item_versions,
)
from khoailanggraph.modules.artifacts.infrastructure.stores.revisions import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.kernel.aggregate_ids import ItemId
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.application.ports import ProjectRuns
    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId


class SqlDocumentVersionStore(DocumentVersionStore):
    """The rows of the artifacts, the items and their revisions."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def artifact(self, artifact_id: ArtifactId) -> VersionedArtifact | None:
        """See the port."""
        row = self._session.get(ArtifactRow, artifact_id)
        return None if row is None else _artifact_of(row)

    def live_artifacts_of(self, project_id: ProjectId) -> Sequence[VersionedArtifact]:
        """See the port."""
        rows = self._session.scalars(
            select(ArtifactRow).where(
                ArtifactRow.project_id == project_id, ArtifactRow.deleted_at.is_(None)
            )
        ).all()
        return [_artifact_of(row) for row in rows]

    def item(self, item_id: ItemId) -> VersionedItem | None:
        """See the port."""
        row = self._session.get(ArtifactItemRow, item_id)
        return None if row is None else _item_of(row)

    def items_of(self, artifact_id: ArtifactId) -> Sequence[VersionedItem]:
        """See the port."""
        rows = self._session.scalars(
            select(ArtifactItemRow).where(ArtifactItemRow.artifact_id == artifact_id)
        ).all()
        return [_item_of(row) for row in rows]

    def artifact_version(
        self, artifact_id: ArtifactId, version: int
    ) -> ArtifactVersionContent | None:
        """See the port."""
        revision = self._session.get(ArtifactRevisionRow, (artifact_id, version))
        if revision is None:
            return None
        snapshot = artifact_snapshot(revision.snapshot_json)
        return ArtifactVersionContent(
            title=snapshot.get("title"),
            summary=snapshot.get("summary"),
            content=snapshot.get("content", {}),
            review_status=snapshot.get("review_status"),
            item_versions={
                ItemId(UUID(entry["item_id"])): entry["version"]
                for entry in item_versions(revision.item_versions_json)
            },
        )

    def artifact_versions(self, artifact_id: ArtifactId) -> Sequence[StoredArtifactVersion]:
        """See the port."""
        revisions = self._session.scalars(
            select(ArtifactRevisionRow)
            .where(ArtifactRevisionRow.artifact_id == artifact_id)
            .order_by(ArtifactRevisionRow.version.desc())
        ).all()
        return [
            StoredArtifactVersion(
                version=revision.version, changed_step_id=revision.changed_step_id
            )
            for revision in revisions
        ]

    def item_version(self, item_id: ItemId, version: int) -> ItemVersionContent | None:
        """See the port."""
        revision = self._session.get(ItemRevisionRow, (item_id, version))
        if revision is None:
            return None
        snapshot = item_snapshot(revision.snapshot_json)
        parent = snapshot.get("parent_item_id")
        return ItemVersionContent(
            content=snapshot.get("content", {}),
            position=snapshot.get("position"),
            parent_id=ItemId(UUID(parent)) if parent else None,
            review_status=snapshot.get("review_status"),
        )

    def save_item(
        self, item: VersionedItem, reason: ChangeReason, by: Origin, now: datetime
    ) -> None:
        """See the port."""
        row = self._session.get_one(ArtifactItemRow, item.id)
        _write_content(row, item.content)
        row.position = item.position
        row.parent_item_id = item.parent_id
        row.review_status = item.review_status
        row.deleted_at = item.deleted_at
        row.version += 1
        origins.write(row, origins.OriginColumns.UPDATED, by)
        row.updated_at = now
        self._session.flush()
        self._session.add(item_revision_row(row, reason, by))
        self._session.flush()
        item.version = row.version

    def save_artifact(
        self, artifact: VersionedArtifact, reason: ChangeReason, by: Origin, now: datetime
    ) -> None:
        """See the port."""
        row = self._session.get_one(ArtifactRow, artifact.id)
        row.title = artifact.title
        row.summary = artifact.summary
        _write_content(row, artifact.content)
        row.review_status = artifact.review_status
        row.deleted_at = artifact.deleted_at
        bump_artifact(self._session, row, reason, by, now)
        artifact.version = row.version


class SqlDocumentVersionUnit(DocumentVersionUnit):
    """The store of the documents over the synchronous side of an async session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write[T](self, work: Callable[[DocumentVersionStore], T]) -> T:
        """See the port."""
        return await self._session.run_sync(lambda sync: work(SqlDocumentVersionStore(sync)))


def user_document_changes(session: AsyncSession, project_runs: ProjectRuns) -> UserDocumentChanges:
    """The restores and the deletions of a user, over the session of the request."""
    return UserDocumentChanges(project_runs, SqlDocumentVersionUnit(session), clock=utcnow)


def restore_documents_before_steps(
    session: Session, project_id: ProjectId, step_ids: Collection[UUID], by: Origin
) -> None:
    """Set the documents of the project back to how they were before the steps `step_ids` ran, in
    the session of the caller."""
    versions = DocumentVersions(SqlDocumentVersionStore(session), clock=utcnow)
    versions.restore_before_steps(project_id, step_ids, by)


def _write_content(row: ArtifactRow | ArtifactItemRow, content: Mapping[str, object]) -> None:
    """Write the content of an entry only when it changed, so that an unchanged one keeps its
    stored bytes."""
    if read_object(row.content_json) != content:
        row.content_json = json_bytes(content)


def _artifact_of(row: ArtifactRow) -> VersionedArtifact:
    return VersionedArtifact(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        summary=row.summary,
        content=read_object(row.content_json),
        review_status=row.review_status,
        version=row.version,
        created_step_id=row.created_step_id,
        deleted_at=row.deleted_at,
    )


def _item_of(row: ArtifactItemRow) -> VersionedItem:
    return VersionedItem(
        id=row.id,
        artifact_id=row.artifact_id,
        content=read_object(row.content_json),
        position=row.position,
        parent_id=row.parent_item_id,
        review_status=row.review_status,
        version=row.version,
        deleted_at=row.deleted_at,
    )
