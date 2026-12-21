"""What a run that continues the work of a project begins with: references to its documents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.domain.statuses import ReviewStatus
from khoailanggraph.features.artifacts.models import ArtifactRow

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.agents.requirements_engineering import StepArtifactSink

# The state fields that hold the items of a kind, and the state fields that hold an artifact.
ITEM_FIELDS = {
    "observations": ("research_corpus", "stakeholder_observation"),
    "personas": ("persona_catalog", "persona"),
    "raw_requirements": ("requirements_analysis", "raw_requirement"),
    "analyzed_requirements": ("requirements_analysis", "analyzed_requirement"),
    "latent_needs": ("requirements_analysis", "latent_need"),
    "assumptions": ("requirements_analysis", "assumption"),
    "ambiguities": ("requirements_analysis", "ambiguity_issue"),
    "conflicts": ("requirements_analysis", "conflict"),
    "requirement_specification": ("requirement_specification", "spec_requirement"),
    "product_backlog": ("product_backlog", "backlog_item"),
}
ARTIFACT_FIELDS = ("elicitation_plan", "research_corpus", "validation_report")
TRANSCRIPT = "interview_transcript"


def project_refs(
    session: Session, artifacts: StepArtifactSink, project_id: UUID
) -> dict[str, object]:
    """The state fields that refer to the documents the project holds now."""
    refs: dict[str, object] = {}
    project = str(project_id)
    for kind in ARTIFACT_FIELDS:
        artifact = artifacts.read_artifact(project, kind)
        if artifact is not None:
            refs[kind] = {
                "artifact_id": artifact["artifact_id"],
                "kind": artifact["kind"],
                "title": artifact["title"],
                "version": artifact["version"],
            }
    for name, (artifact_kind, item_kind) in ITEM_FIELDS.items():
        holder = artifacts.read_artifact(project, artifact_kind)
        if holder is None:
            continue
        refs[name] = [
            {
                "item_id": item["item_id"],
                "kind": item["kind"],
                "key": item["key"],
                "version": item["version"],
            }
            for item in holder["items"]
            if item["kind"] == item_kind and item["review_status"] != ReviewStatus.SUPERSEDED
        ]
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
