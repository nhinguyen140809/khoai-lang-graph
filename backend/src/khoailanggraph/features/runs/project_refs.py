"""What a run that continues the work of a project begins with: references to its documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactRow
from khoailanggraph.modules.workflow.requirements_engineering import StagedEntryReader, next_persona
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.domain.staged_entries import StagedEntryLookup
    from khoailanggraph.modules.workflow.requirements_engineering import ItemRecord, REState

# The state fields that hold an artifact. The items of an artifact are read when a step runs.
ARTIFACT_FIELDS = ("elicitation_plan", "research_corpus", "validation_report")
TRANSCRIPT = "interview_transcript"


def project_refs(
    session: Session, entries: StagedEntryLookup, project_id: UUID
) -> dict[str, object]:
    """The state fields that refer to the documents the project holds now, as `entries` reads
    them."""
    reader = StagedEntryReader(entries)
    refs: dict[str, object] = {}
    project = str(project_id)
    for kind in ARTIFACT_FIELDS:
        artifact = reader.read_artifact(project, ArtifactKind(kind))
        if artifact is not None:
            refs[kind] = {
                "artifact_id": artifact["artifact_id"],
                "kind": artifact["kind"],
                "title": artifact["title"],
                "version": artifact["version"],
            }
    transcripts = session.scalars(
        select(ArtifactRow).where(
            ArtifactRow.project_id == project_id, ArtifactRow.kind == TRANSCRIPT
        )
    )
    refs["interview_transcripts"] = [
        {
            "artifact_id": str(row.id),
            "kind": row.kind,
            "title": row.title,
            "version": row.version,
        }
        for row in transcripts
    ]
    return refs


def heard_persona(state: REState, entries: StagedEntryLookup) -> ItemRecord | None:
    """The persona that an interview step hears, as `entries` reads the project."""
    return next_persona(state, StagedEntryReader(entries))
