"""The personas of a project when they are revised: which stay, and whom the interviews still need.

A persona that nobody asked to change keeps its key, the edits of the user and its interview. Only
a persona that is new, or that takes the place of another, is interviewed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, ItemRef

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink, ItemRecord

INTERVIEWED = "completed"


class InterviewsToHold(TypedDict):
    """The fields of the state that say whom to interview, and where the interviews stand."""

    personas: list[ItemRef]
    interview_transcripts: list[ArtifactRef]
    interview_turn: int
    active_persona_index: int
    interviewer_stop: bool


def write_catalog(sink: ArtifactSink, project_id: str, content: dict[str, object]) -> ArtifactRef:
    """The catalog of interviewees: a new one, or a new version of the one the project has."""
    current = sink.read_artifact(project_id, "persona_catalog")
    if current is None:
        return sink.create_artifact(
            project_id, "persona_catalog", title="Interviewees", content=content
        )
    return sink.update_artifact_content(current["artifact_id"], content)


def interviews_to_hold(
    sink: ArtifactSink, project_id: str, kept: Sequence[ItemRecord], added: Sequence[ItemRef]
) -> InterviewsToHold:
    """The state from which the interviews go on: the personas whose interview is finished come
    first and the cursor stands after them, on the first persona who has not been heard."""
    heard = [entry for entry in kept if entry["content"].get("interview_status") == INTERVIEWED]
    waiting = [entry for entry in kept if entry not in heard]
    return InterviewsToHold(
        personas=[*map(_item_ref, [*heard, *waiting]), *added],
        interview_transcripts=_transcripts_of(sink, project_id, kept),
        interview_turn=0,
        active_persona_index=len(heard),
        interviewer_stop=False,
    )


def _item_ref(item: ItemRecord) -> ItemRef:
    return ItemRef(
        item_id=item["item_id"], kind=item["kind"], key=item["key"], version=item["version"]
    )


def _transcripts_of(
    sink: ArtifactSink, project_id: str, personas: Sequence[ItemRecord]
) -> list[ArtifactRef]:
    """The interviews that were held or begun with these personas."""
    found = (
        sink.read_artifact(project_id, "interview_transcript", subject_id=entry["item_id"])
        for entry in personas
    )
    return [
        ArtifactRef(
            artifact_id=record["artifact_id"],
            kind=record["kind"],
            title=record["title"],
            version=record["version"],
        )
        for record in found
        if record is not None
    ]
