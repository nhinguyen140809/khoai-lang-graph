"""Bringing the documents of a project back to the point a retry starts from.

The steps after the chosen one changed documents that the state saved before it knows nothing
about. Before the new run starts, each live artifact of the project is set back to the last
version that none of those steps wrote (as a new version with the change reason `restored`, which
also removes the items the steps added), and each artifact that one of those steps created is
deleted with its items. Nothing is lost: every version stays in the revisions.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.features.artifacts import editing
from khoailanggraph.features.artifacts.models import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    TraceLinkRow,
)
from khoailanggraph.features.artifacts.service import bump_artifact, item_revision_row
from khoailanggraph.features.runs.models import RunStepRow

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.platform.origin import Origin


def bring_back(session: Session, project_id: UUID, from_step: RunStepRow, by: Origin) -> None:
    """Set the documents of the project back to how they were before `from_step` ran."""
    later = {
        step_id
        for step_id in session.scalars(
            select(RunStepRow.id).where(
                RunStepRow.run_id == from_step.run_id,
                RunStepRow.sequence >= from_step.sequence,
            )
        )
    }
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
    _bring_back_links_removed_since(session, project_id, from_step, later)


def _drop_links_of_later_steps(session: Session, project_id: UUID, later: set[UUID]) -> None:
    """Remove the links that a replayed step wrote: they describe documents that were put back."""
    now = datetime.now(UTC)
    for link in session.scalars(
        select(TraceLinkRow).where(
            TraceLinkRow.project_id == project_id,
            TraceLinkRow.deleted_at.is_(None),
            TraceLinkRow.created_by_step_id.in_(later),
        )
    ).all():
        link.deleted_at = now
    session.flush()


def _bring_back_links_removed_since(
    session: Session, project_id: UUID, from_step: RunStepRow, later: set[UUID]
) -> None:
    """Bring back the links that were taken out after `from_step` began.

    A row keeps no record of the step that removed it, but it keeps when: a link removed after the
    step began was removed by that step or one after it (an agent that moves a story to the
    requirement that replaced another, or writes a link again), and the documents are put back to
    how they were before the step, links included. A link one of those steps wrote is not one of
    them: it is dropped above."""
    if from_step.started_at is None:
        return
    for link in session.scalars(
        select(TraceLinkRow)
        .where(
            TraceLinkRow.project_id == project_id,
            TraceLinkRow.deleted_at.is_not(None),
            TraceLinkRow.deleted_at >= from_step.started_at,
        )
        .execution_options(populate_existing=True)
    ).all():
        if link.created_by_step_id in later:
            continue
        twin = session.scalar(
            select(TraceLinkRow.id).where(
                TraceLinkRow.source_item_id == link.source_item_id,
                TraceLinkRow.target_item_id == link.target_item_id,
                TraceLinkRow.link_type == link.link_type,
                TraceLinkRow.deleted_at.is_(None),
            )
        )
        if twin is None:
            link.deleted_at = None
    session.flush()


def _delete_with_items(session: Session, artifact: ArtifactRow, by: Origin) -> None:
    now = datetime.now(UTC)
    for item in session.scalars(
        select(ArtifactItemRow).where(
            ArtifactItemRow.artifact_id == artifact.id, ArtifactItemRow.deleted_at.is_(None)
        )
    ).all():
        item.deleted_at = now
        item.version += 1
        session.add(item_revision_row(item, "deleted", by))
    artifact.deleted_at = now
    bump_artifact(session, artifact, "deleted", by)


__all__ = ["bring_back"]
