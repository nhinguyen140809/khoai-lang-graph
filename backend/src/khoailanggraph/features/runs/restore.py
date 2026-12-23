"""Bringing the documents of a project back to the point a retry starts from.

The steps after the chosen one changed documents that the state saved before it knows nothing
about. Before the new run starts, each live artifact of the project is set back to the last
version that none of those steps wrote (as a new version with the change reason `restored`, which
also removes the items the steps added), and each artifact that one of those steps created is
deleted with its items. Nothing is lost: every version stays in the revisions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.domain.statuses import ChangeReason
from khoailanggraph.features.runs.models import RunStepRow
from khoailanggraph.modules.artifacts.infrastructure import editing
from khoailanggraph.modules.artifacts.infrastructure.revisions import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    TraceLinkRow,
)
from khoailanggraph.platform.clock import utcnow

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.platform.origin import Origin


def bring_back(session: Session, project_id: UUID, from_step: RunStepRow, by: Origin) -> None:
    """Set the documents of the project back to how they were before `from_step` ran."""
    later = set(
        session.scalars(
            select(RunStepRow.id).where(
                RunStepRow.run_id == from_step.run_id,
                RunStepRow.sequence >= from_step.sequence,
            )
        )
    )
    artifacts = session.scalars(
        select(ArtifactRow).where(
            ArtifactRow.project_id == project_id, ArtifactRow.deleted_at.is_(None)
        )
    ).all()
    for artifact in artifacts:
        if artifact.created_step_id in later:
            _delete_with_items(session, artifact, by)
            continue
        revisions = session.scalars(
            select(ArtifactRevisionRow)
            .where(ArtifactRevisionRow.artifact_id == artifact.id)
            .order_by(ArtifactRevisionRow.version.desc())
        ).all()
        target = next((rev for rev in revisions if rev.changed_step_id not in later), None)
        if target is not None and target.version != artifact.version:
            editing.restore_artifact(session, artifact.id, target.version, by)
    _drop_links_of_later_steps(session, project_id, later)


def _drop_links_of_later_steps(session: Session, project_id: UUID, later: set[UUID]) -> None:
    """Remove the links that a replayed step wrote: they describe documents that were put back.

    A link a later step removed is not brought back, because a row keeps no record of the step
    that removed it; the coverage view reports the gap instead.
    """
    now = utcnow()
    for link in session.scalars(
        select(TraceLinkRow).where(
            TraceLinkRow.project_id == project_id,
            TraceLinkRow.deleted_at.is_(None),
            TraceLinkRow.created_by_step_id.in_(later),
        )
    ).all():
        link.deleted_at = now
    session.flush()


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


__all__ = ["bring_back"]
