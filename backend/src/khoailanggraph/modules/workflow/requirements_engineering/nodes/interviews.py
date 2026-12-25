"""What the interviewer, the persona agent and the analyst share about an interview: its transcript,
its status and its last messages."""

from typing import Any

from khoailanggraph.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.application.ports import (
    ItemRecord,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_engineering import (
    kinds,
)
from khoailanggraph.modules.workflow.requirements_engineering.state import (
    REState,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    StepContext,
)

INTERVIEWER_KEY = "interviewer"


def set_interview_status(step: StepContext, persona_id: str, status: str) -> None:
    """Where the interview of a persona stands, written on the persona when it changes."""
    if step.entries.read_item(persona_id)["content"].get("interview_status") == status:
        return
    step.changes.update_item_content(
        persona_id, {"interview_status": status}, reason=ChangeReason.GENERATED
    )


def transcript_of(
    step: StepContext, persona: ItemRecord
) -> tuple[dict[str, Any], list[ItemRecord]]:
    """The interview transcript of one persona, created on the first question."""
    record = step.entries.read_artifact(
        step.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
    )
    if record is not None:
        return dict(record), step.entries.read_items(record["artifact_id"])
    created = step.changes.create_artifact(
        step.project_id,
        kinds.INTERVIEW_TRANSCRIPT,
        title=f"Interview with {persona['content'].get('name', persona['key'])}",
        content={
            "participants": [
                {
                    "key": INTERVIEWER_KEY,
                    "name": "Interviewer",
                    "role": "interviewer",
                    "item_id": None,
                },
                {
                    "key": str(persona["key"]),
                    "name": str(persona["content"].get("name", persona["key"])),
                    "role": "persona",
                    "item_id": str(persona["item_id"]),
                },
            ],
            "status": "in_progress",
            "turn_count": 0,
            "stop_reason": None,
            "data_coverage": [],
            "top_findings": [],
            "follow_ups": [],
        },
        subject_id=persona["item_id"],
    )
    set_interview_status(step, str(persona["item_id"]), "in_progress")
    # The reference of a new artifact has no content; the record that is read back does.
    record = step.entries.read_artifact(
        step.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
    )
    return dict(record or created), []


def recent_messages(context: RunContext, messages: list[ItemRecord]) -> list[ItemRecord]:
    """The last messages of an interview, which is what a model reads of it."""
    return messages[-context.max_interview_messages :]


def merge_transcripts(state: REState, transcript: dict[str, Any]) -> list[dict[str, Any]]:
    """The transcript refs of the state, with `transcript` added or refreshed."""
    kept = [
        dict(existing)
        for existing in state.get("interview_transcripts", [])
        if existing["artifact_id"] != transcript["artifact_id"]
    ]
    kept.append(transcript)
    return kept
