"""The artifacts of a kind as the changes of a step leave them."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry
from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
from support.in_memory_entries import InMemoryEntryLookup

PROJECT = ProjectId(uuid4())
TRANSCRIPT = ArtifactKind("interview_transcript")
PLAN = ArtifactKind("elicitation_plan")


def _artifact(title: str, kind: ArtifactKind = TRANSCRIPT) -> ArtifactEntry:
    return ArtifactEntry(
        id=ArtifactId(uuid4()), project_id=PROJECT, kind=kind, title=title, content={}
    )


def test_a_changed_artifact_keeps_its_place_and_a_new_one_comes_last() -> None:
    saved = InMemoryEntryLookup()
    first, second = _artifact("first"), _artifact("second")
    saved.artifacts = {first.id: first, second.id: second, **_one(_artifact("plan", PLAN))}
    staged = StagedEntryLookup(saved)
    changed = staged.put_artifact(replace(first, version=2))
    added = staged.put_artifact(_artifact("third"))

    listed = staged.artifacts_of_kind(PROJECT, TRANSCRIPT)

    assert listed == [changed, second, added]


def _one(artifact: ArtifactEntry) -> dict[ArtifactId, ArtifactEntry]:
    return {artifact.id: artifact}
