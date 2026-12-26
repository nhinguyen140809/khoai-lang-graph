"""The personas of a project when they are revised: which stay, and whom the interviews still need.

A persona that nobody asked to change keeps its key, the edits of the user and its interview. Only
a persona that is new, or that takes the place of another, is interviewed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.workflow.requirements_engineering.kinds import (
    INTERVIEW_TRANSCRIPT,
)
from khoailanggraph.modules.workflow.requirements_engineering.refs import artifact_ref
from khoailanggraph.modules.workflow.requirements_engineering.state import ArtifactRef  # noqa: TC001 - the fields of a typed dict

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        EntryReader,
        ItemRecord,
    )


class InterviewsToHold(TypedDict):
    """The fields of the state that say whom to interview, and where the interviews stand."""

    heard_personas: list[str]
    interview_transcripts: list[ArtifactRef]
    interview_turn: int
    interviewer_stop: bool


def interviews_to_hold(
    entries: EntryReader, project_id: str, kept: Sequence[ItemRecord], *, adds: bool
) -> InterviewsToHold:
    """The state from which the interviews go on: the personas whose interview is finished count
    as heard, and the interviews are over when no other persona is kept and none `adds`."""
    heard = [
        entry["key"]
        for entry in kept
        if entry["content"].get("interview_status") == InterviewStatus.COMPLETED
    ]
    return InterviewsToHold(
        heard_personas=heard,
        interview_transcripts=_transcripts_of(entries, project_id, kept),
        interview_turn=0,
        interviewer_stop=len(heard) == len(kept) and not adds,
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
