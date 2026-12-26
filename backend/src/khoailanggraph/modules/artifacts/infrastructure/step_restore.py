"""Bringing the documents of a project back to how they were before some steps of a run.

Each live artifact of the project is set back to the last version that none of the steps wrote (as
a new version with the change reason `restored`, which also removes the items the steps added), and
each artifact that one of the steps created is deleted with its items. Nothing is lost: every
version stays in the revisions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.artifacts.infrastructure import user_versions
from khoailanggraph.modules.artifacts.infrastructure.revisions import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
)
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.shared.database.origin import Origin
    from khoailanggraph.shared.types.aggregate_ids import ProjectId


def restore_documents_before_steps(
    session: Session, project_id: ProjectId, step_ids: Collection[UUID], by: Origin
) -> None:
    """Set the documents of the project back to how they were before the steps `step_ids` ran."""
    artifacts = session.scalars(
        select(ArtifactRow).where(
            ArtifactRow.project_id == project_id, ArtifactRow.deleted_at.is_(None)
        )
    ).all()
    for artifact in artifacts:
        if artifact.created_step_id in step_ids:
            _delete_with_items(session, artifact, by)
            continue
        revisions = session.scalars(
            select(ArtifactRevisionRow)
            .where(ArtifactRevisionRow.artifact_id == artifact.id)
            .order_by(ArtifactRevisionRow.version.desc())
        ).all()
        target = next((rev for rev in revisions if rev.changed_step_id not in step_ids), None)
        if target is not None and target.version != artifact.version:
            user_versions.put_artifact_back(session, artifact.id, target.version, by)


def _delete_with_items(session: Session, artifact: ArtifactRow, by: Origin) -> None:
    now = utcnow()
    for item in session.scalars(
        select(ArtifactItemRow).where(
            ArtifactItemRow.artifact_id == artifact.id, ArtifactItemRow.deleted_at.is_(None)
        )
    ).all():
        item.deleted_at = now
        item.version += 1
        session.add(item_revision_row(item, ChangeReason.DELETED, by))
    artifact.deleted_at = now
    bump_artifact(session, artifact, ChangeReason.DELETED, by)
