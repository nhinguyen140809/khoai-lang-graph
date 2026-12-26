"""The reference that the state keeps of a record: what it is, and the version that was read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.ports import ArtifactRef
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    ItemRef,
    REStateUpdate,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactRecord,
        EntryReader,
        ItemRecord,
    )


def item_ref(item: ItemRecord) -> ItemRef:
    """The reference to an item."""
    return ItemRef(
        item_id=item["item_id"], kind=item["kind"], key=item["key"], version=item["version"]
    )


def artifact_ref(record: ArtifactRecord) -> ArtifactRef:
    """The reference to an artifact."""
    return ArtifactRef(
        artifact_id=record["artifact_id"],
        kind=record["kind"],
        title=record["title"],
        version=record["version"],
    )


def project_document_refs(entries: EntryReader, project_id: str) -> REStateUpdate:
    """The state fields that refer to the documents the project holds now, for a run that
    continues its work: the newest plan, corpus and validation report, and every interview
    transcript. A document that the project does not hold leaves its field out."""
    refs = REStateUpdate(
        interview_transcripts=entries.read_artifact_refs(project_id, kinds.INTERVIEW_TRANSCRIPT)
    )
    if plans := entries.read_artifact_refs(project_id, kinds.ELICITATION_PLAN):
        refs["elicitation_plan"] = plans[-1]
    if corpora := entries.read_artifact_refs(project_id, kinds.RESEARCH_CORPUS):
        refs["research_corpus"] = corpora[-1]
    if reports := entries.read_artifact_refs(project_id, kinds.VALIDATION_REPORT):
        refs["validation_report"] = reports[-1]
    return refs
