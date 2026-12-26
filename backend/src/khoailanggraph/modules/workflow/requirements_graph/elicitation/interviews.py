"""What the interviewer, the persona agent and the analyst share about an interview: its transcript,
its status and its last messages."""

from typing import TypedDict

from pydantic import TypeAdapter

from khoailanggraph.modules.artifacts.domain.content.artifacts.interview_transcript import (
    ParticipantRole,
    TranscriptStatus,
)
from khoailanggraph.modules.artifacts.domain.content.items import PersonaContent
from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    ArtifactRef,
    ItemRecord,
)
from khoailanggraph.modules.workflow.application.run_context import InterviewWindow, RunContext
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
)

INTERVIEWER_KEY = "interviewer"


def set_interview_status(step: StepContext, persona_id: str, status: InterviewStatus) -> None:
    """Where the interview of a persona stands, written on the persona when it changes."""
    if content_of(step.entries.read_item(persona_id), PersonaContent).interview_status is status:
        return
    step.changes.update_item_content(
        persona_id, {"interview_status": status}, reason=ChangeReason.GENERATED
    )


class StoredParticipant(TypedDict):
    """A person of an interview, as the transcript keeps it: the persona has the id of its item."""

    key: str
    role: ParticipantRole
    item_id: str | None


_PARTICIPANTS = TypeAdapter(list[StoredParticipant])


def participants_of(transcript: ArtifactRecord) -> list[StoredParticipant]:
    """The people of an interview: the interviewer first, then the persona."""
    return _PARTICIPANTS.validate_python(transcript["content"].get("participants", []))


def transcript_of(
    step: StepContext, persona: ItemRecord
) -> tuple[ArtifactRecord, list[ItemRecord]]:
    """The interview transcript of one persona, created on the first question."""
    record = step.entries.read_artifact(
        step.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
    )
    if record is not None:
        return record, step.entries.read_items(record["artifact_id"])
    created = step.changes.create_artifact(
        step.project_id,
        kinds.INTERVIEW_TRANSCRIPT,
        title=f"Interview with {persona['content'].get('name', persona['key'])}",
        content={
            "participants": [
                {
                    "key": INTERVIEWER_KEY,
                    "name": "Interviewer",
                    "role": ParticipantRole.INTERVIEWER,
                    "item_id": None,
                },
                {
                    "key": str(persona["key"]),
                    "name": content_of(persona, PersonaContent).name,
                    "role": ParticipantRole.PERSONA,
                    "item_id": str(persona["item_id"]),
                },
            ],
            "status": TranscriptStatus.IN_PROGRESS,
            "turn_count": 0,
            "stop_reason": None,
            "data_coverage": [],
            "top_findings": [],
            "follow_ups": [],
        },
        subject_id=persona["item_id"],
    )
    set_interview_status(step, str(persona["item_id"]), InterviewStatus.IN_PROGRESS)
    # The reference of a new artifact has no content; the record that is read back does.
    record = step.entries.read_artifact(
        step.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
    )
    if record is None:
        msg = f"the transcript {created['artifact_id']} was created and cannot be read back"
        raise LookupError(msg)
    return record, []


def recent_messages(context: RunContext, messages: list[ItemRecord]) -> list[ItemRecord]:
    """The last messages of an interview, which is what a model reads of it."""
    return messages[-context.element(InterviewWindow).max_messages :]


def merge_transcripts(state: REState, transcript: ArtifactRef) -> list[ArtifactRef]:
    """The transcript refs of the state, with `transcript` added or refreshed."""
    kept = [
        existing
        for existing in state.get("interview_transcripts", [])
        if existing["artifact_id"] != transcript["artifact_id"]
    ]
    kept.append(transcript)
    return kept
