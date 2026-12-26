"""The personas of a project when they are revised: which stay, and whom the interviews still need.

A persona that nobody asked to change keeps its key, the edits of the user and its interview. Only
a persona that is new, or that takes the place of another, is interviewed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import PersonaContent
from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    INTERVIEW_TRANSCRIPT,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.step.refs import artifact_ref

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactRef,
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REStateUpdate,
    )


def interviews_to_hold(
    entries: EntryReader, project_id: str, kept: Sequence[ItemRecord], *, adds: bool
) -> REStateUpdate:
    """The state from which the interviews go on: the personas whose interview is finished count
    as heard, and the interviews are over when no other persona is kept and none `adds`."""
    heard = [
        entry["key"]
        for entry in kept
        if content_of(entry, PersonaContent).interview_status is InterviewStatus.COMPLETED
    ]
    return {
        "heard_personas": heard,
        "interview_transcripts": _transcripts_of(entries, project_id, kept),
        "interview_turn": 0,
        "interviewer_stop": len(heard) == len(kept) and not adds,
    }


def _transcripts_of(
    entries: EntryReader, project_id: str, personas: Sequence[ItemRecord]
) -> list[ArtifactRef]:
    """The interviews that were held or begun with these personas."""
    found = (
        entries.read_artifact(project_id, INTERVIEW_TRANSCRIPT, subject_id=entry["item_id"])
        for entry in personas
    )
    return [artifact_ref(record) for record in found if record is not None]
