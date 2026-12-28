"""What the interviewer, the persona agent and the analyst share about an interview: its transcript,
its status, and what a model reads of its messages."""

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
    SummaryScope,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.step.conversation_memory import (
    RecalledConversation,
    recalled,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
)
from khoailanggraph.shared.agents.memory import MemoryItem
from khoailanggraph.shared.ids.numbered_keys import nested_number
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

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


def remembered_interview(  # noqa: PLR0913 - what a reading of an interview depends on
    context: RunContext,
    step: StepContext,
    role: AgentRole,
    *,
    transcript: ArtifactRecord,
    persona: ItemRecord,
    messages: list[ItemRecord],
    makes_summary: bool,
) -> RecalledConversation:
    """What `role` reads of the interview of `persona`, whose messages are `messages`: the
    summary of its older turns, and the newest turns word for word, as one line each, by the
    conversation of the role in the definition. With `makes_summary`, the turns that are due are
    summed up now, and the summary is kept with the step; otherwise the role reads every turn
    after the latest summary."""
    conversation = run_definition_of(context).roles.conversation_of(role)
    if conversation is None:
        msg = f"the role {role} holds no conversation"
        raise LookupError(msg)
    ordered = sorted(messages, key=lambda message: nested_number(str(message["key"])))
    lines = transcript_lines(str(persona["key"]), ordered)
    items = [
        MemoryItem(str(message["item_id"]), line)
        for message, line in zip(ordered, lines, strict=True)
    ]
    scope = SummaryScope(MemoryScopeKind.INTERVIEW, str(transcript["artifact_id"]))
    memory = recalled(
        context, role, scope, items, conversation.summary, makes_summary=makes_summary
    )
    if memory.made is not None:
        step.summaries.append(memory.made)
    return memory


def read_word_for_word(
    memory: RecalledConversation, messages: list[ItemRecord]
) -> list[ItemRecord]:
    """The messages that a model reads word for word, in the order of `messages`."""
    shown = {item.source_id for item in memory.word_for_word}
    return [message for message in messages if str(message["item_id"]) in shown]


def merge_transcripts(state: REState, transcript: ArtifactRef) -> list[ArtifactRef]:
    """The transcript refs of the state, with `transcript` added or refreshed."""
    kept = [
        existing
        for existing in state.get("interview_transcripts", [])
        if existing["artifact_id"] != transcript["artifact_id"]
    ]
    kept.append(transcript)
    return kept
