"""The personas of a project when they are revised: which stay, and whom the interviews still need.

A persona that nobody asked to change keeps its key, the edits of the user and its interview. Only
a persona that is new, or that takes the place of another, is interviewed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.agents.requirements_engineering.kinds import (
    INTERVIEW_TRANSCRIPT,
)
from khoailanggraph.agents.requirements_engineering.refs import artifact_ref, item_ref
from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, ItemRef  # noqa: TC001 - the fields of a typed dict

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.agents.requirements_engineering.ports import EntryReader, ItemRecord

INTERVIEWED = "completed"


class InterviewsToHold(TypedDict):
    """The fields of the state that say whom to interview, and where the interviews stand."""

    personas: list[ItemRef]
    interview_transcripts: list[ArtifactRef]
    interview_turn: int
    active_persona_index: int
    interviewer_stop: bool


def interviews_to_hold(
    entries: EntryReader, project_id: str, kept: Sequence[ItemRecord], added: Sequence[ItemRef]
) -> InterviewsToHold:
    """The state from which the interviews go on: the personas whose interview is finished come
    first and the cursor stands after them, on the first persona who has not been heard."""
    heard = [entry for entry in kept if entry["content"].get("interview_status") == INTERVIEWED]
    waiting = [entry for entry in kept if entry not in heard]
    return InterviewsToHold(
        personas=[*map(item_ref, [*heard, *waiting]), *added],
        interview_transcripts=_transcripts_of(entries, project_id, kept),
        interview_turn=0,
        active_persona_index=len(heard),
        interviewer_stop=False,
    )


def _transcripts_of(
    entries: EntryReader, project_id: str, personas: Sequence[ItemRecord]
) -> list[ArtifactRef]:
    """The interviews that were held or begun with these personas."""
    found = (
        entries.read_artifact(project_id, INTERVIEW_TRANSCRIPT, subject_id=entry["item_id"])
        for entry in personas
    )
    return [artifact_ref(record) for record in found if record is not None]
