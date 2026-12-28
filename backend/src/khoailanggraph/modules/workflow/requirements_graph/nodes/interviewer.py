"""The interviewer: asks each persona the questions of the plan, one turn at a time, records what
each answer gave, and closes the interview."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.artifacts.domain.content.artifacts.interview_transcript import (
    InterviewStopReason,
    ParticipantRole,
    TranscriptStatus,
)
from khoailanggraph.modules.artifacts.domain.content.items import (
    InterviewMessageContent,
)
from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    ArtifactRef,
    ItemRecord,
    RunLimitError,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_view,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    kinds,
    node_ids,
    value_lists,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interview_coverage import (
    DataCoverage,
    coverage_lines,
    coverage_of,
    data_items_of,
    open_assumptions_lines,
    plan_data_items,
    plan_lines_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interview_turn_policy import (
    interview_stops,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    INTERVIEWER_KEY,
    merge_transcripts,
    participants_of,
    read_word_for_word,
    remembered_interview,
    set_interview_status,
    transcript_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
    interviewer_output_for,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.conversation_memory import (
    RecalledConversation,
)
from khoailanggraph.modules.workflow.requirements_graph.step.refs import artifact_ref
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    AskingLoop,
    hand_in_after_asking,
    works_with_tools,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.shared.agents.context import SectionText

logger = structlog.get_logger(__name__)


def _opening_question(step: ReadingStep) -> str:
    """The first opening question of the elicitation plan; empty when there is none."""
    plan = read_stored_plan(step)
    questions = [] if plan is None else plan.get("opening_questions", [])
    return questions[0] if questions else ""


@dataclass(frozen=True)
class _Interview:
    """The persona that is interviewed, the messages of the interview so far, and what the
    interviewer reads of them."""

    persona: ItemRecord
    messages: list[ItemRecord]
    memory: RecalledConversation


def _interview_of(
    context: RunContext,
    step: StepContext,
    persona: ItemRecord,
    transcript: ArtifactRecord,
    messages: list[ItemRecord],
) -> _Interview:
    """The interview of `persona` as the interviewer reads it; the interviewer sums up its older
    turns when they are due."""
    memory = remembered_interview(
        context,
        step,
        roles.INTERVIEWER,
        transcript=transcript,
        persona=persona,
        messages=messages,
        makes_summary=True,
    )
    return _Interview(persona, messages, memory)


def _ask_interviewer(
    state: REState,
    context: RunContext,
    step: StepContext,
    interview: _Interview,
    *,
    limit_reached: bool,
) -> InterviewerTurnOutput:
    """One turn of the interviewer: the next question, or the stop with the summary of the
    interview. With `limit_reached` the turn limit ended the interview: the interviewer writes
    the summary and asks nothing."""
    run_config = step.run_config
    persona, messages = interview.persona, interview.messages
    plan = read_stored_plan(step)
    plan_lines = "(no plan)" if plan is None else plan_lines_of(plan)
    data_items = plan_data_items(plan)
    schema = interviewer_output_for(
        data_items,
        [] if plan is None else plan.get("topics", []),
        [str(message["key"]) for message in messages],
    )
    sections: dict[str, SectionText] = {
        "output_language": run_config.output_language.english_name,
        "plan": plan_lines,
        "coverage": coverage_lines(data_items, messages),
        "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
        "interview_summary": interview.memory.summary,
        "transcript": "\n".join(item.text for item in interview.memory.word_for_word)
        or "(none yet; this is the opening turn)",
        "turn": str(int(state["interview_turn"]) + 1),
        "max_turns": str(run_config.parameters.max_turns),
        # Said either way: an empty tag was read as a reached limit, and the interviewer
        # ended interviews before their first question (5 of 6 replays of a real turn).
        "limit_reached": "yes" if limit_reached else "no",
        "directive": step.brief.instruction(
            step.brief.decisions(node_ids.CHECKPOINT_PERSONAS),
            step.brief.feedback(node_ids.CHECKPOINT_ANALYSIS),
        ),
        "open_assumptions": open_assumptions_lines(step),
    }
    run_definition = run_definition_of(context)
    if works_with_tools(run_definition, roles.INTERVIEWER):
        asking = AskingLoop(roles.INTERVIEWER, node_ids.INTERVIEWER, schema)
        return hand_in_after_asking(context, step, run_definition, asking, sections)
    turn: InterviewerTurnOutput = invoke(
        roles.INTERVIEWER, context, schema, sections, SCHEMA_SAYS_ALL
    )
    return turn


def _close_interview(
    step: StepContext,
    transcript: ArtifactRecord,
    stop_reason: InterviewStopReason,
    turn: InterviewerTurnOutput,
    coverage: list[DataCoverage],
) -> ArtifactRef:
    """End the interview of a persona: the transcript is completed, and the sentence that the
    interviewer wrote about what the persona said becomes its summary. What the interviewer
    tells the user about the interview is the report, a message of the chat."""
    closed = step.changes.update_artifact_content(
        transcript["artifact_id"],
        dict(transcript["content"])
        | {
            "status": TranscriptStatus.COMPLETED,
            "stop_reason": stop_reason,
            "data_coverage": coverage,
            "top_findings": list(turn.top_findings),
            "follow_ups": list(turn.follow_ups),
        },
    )
    for participant in participants_of(transcript):
        if participant["role"] == ParticipantRole.PERSONA and participant["item_id"] is not None:
            set_interview_status(step, participant["item_id"], InterviewStatus.COMPLETED)
    if turn.summary:
        step.changes.set_artifact_summary(transcript["artifact_id"], turn.summary)
    else:
        logger.warning("interview closed without a summary", artifact=transcript["artifact_id"])
    if turn.report:
        step.add_report(turn.report)
    return closed


def _merged(state: REState, updates: REStateUpdate) -> REState:
    """The state with a partial update applied (LangGraph merges these the same way)."""
    return {**state, **updates}


@safe_node(node_ids.INTERVIEWER)
def interviewer_node(  # noqa: D103 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    max_turns = step.run_config.parameters.max_turns
    entries = step.entries
    # Cursor changes survive this invocation: they all go into one update dict.
    cursor: REStateUpdate = {}
    if orchestrator.interviews_complete(state):
        cursor.update(orchestrator.open_cycle_update())
        state = _merged(state, cursor)
    # The interview closed last in this step, which the update hands on when nobody is left.
    transcripts: list[ArtifactRef] = state.get("interview_transcripts", [])

    while (persona := orchestrator.next_persona(state, entries)) is not None:
        if orchestrator.exceeded_max_turns(state, turns_per_persona=max_turns):
            transcript, messages = transcript_of(step, persona)
            interview = _interview_of(context, step, persona, transcript, messages)
            last = _ask_interviewer(state, context, step, interview, limit_reached=True)
            _record_what_the_last_answer_gave(step, messages, last)
            closed = _close_interview(
                step,
                transcript,
                InterviewStopReason.MAX_TURNS,
                last,
                coverage_of(data_items_of(step), messages, last.covered_by_last_answer),
            )
            transcripts = merge_transcripts(state, closed)
            cursor.update(orchestrator.advance_update(state, persona))
            state = _merged(state, cursor)
            continue

        transcript, messages = transcript_of(step, persona)
        turn_no = int(state["interview_turn"]) + 1
        interview = _interview_of(context, step, persona, transcript, messages)
        turn = _ask_interviewer(state, context, step, interview, limit_reached=False)

        # Gate point 1/3 (interview_turn_policy).
        stop = interview_stops(
            context,
            step,
            persona=persona,
            transcript=transcript,
            read_messages=read_word_for_word(interview.memory, messages),
            turn=turn,
            turn_no=turn_no,
        )

        # An interview does not end before its first question: when the interviewer wrote none,
        # the one that the plan opens with is asked.
        if not messages:
            question = turn.question.strip() or _opening_question(step)
            if question:
                turn = turn.model_copy(update={"question": question})
                stop = False

        _record_what_the_last_answer_gave(step, messages, turn)
        if stop:
            closed = _close_interview(
                step,
                transcript,
                InterviewStopReason.INTERVIEWER_STOPPED,
                turn,
                coverage_of(data_items_of(step), messages, turn.covered_by_last_answer),
            )
            transcripts = merge_transcripts(state, closed)
            cursor.update(orchestrator.advance_update(state, persona))
            state = _merged(state, cursor)
            continue

        step.changes.add_item(
            transcript["artifact_id"],
            kinds.INTERVIEW_MESSAGE,
            {
                "turn": turn_no,
                "speaker": INTERVIEWER_KEY,
                "content": turn.question,
                "iteration": int(state["iteration_count"]),
                "topic": turn.topic,
                "message_kind": (
                    value_lists.OPENING_MESSAGE
                    if not messages
                    else (turn.question_kind or value_lists.FOLLOW_UP_MESSAGE)
                ),
                "follows_up_on": turn.follows_up_on,
                "covers": [],
            },
        )
        cursor["interview_transcripts"] = merge_transcripts(state, artifact_ref(transcript))
        return cursor
    cursor["interviewer_stop"] = True
    cursor["interview_transcripts"] = transcripts
    return cursor


ITEM_WRITE_ATTEMPTS = 3


def _record_what_the_last_answer_gave(
    step: StepContext, messages: Sequence[ItemRecord], turn: InterviewerTurnOutput
) -> None:
    """The interviewer judged what the last answer of the persona told: it is written on that
    message, which the persona never reads.

    Another run of the project may write the same message in between, so the write carries the
    version it read and is tried again with a fresh read; a message that keeps moving fails the run
    with `item_conflict` (runtime.md §6).
    """
    if not messages or content_of(messages[-1], InterviewMessageContent).speaker == INTERVIEWER_KEY:
        return
    answer_id = str(messages[-1]["item_id"])
    current = messages[-1]
    for attempt in range(ITEM_WRITE_ATTEMPTS):
        current = step.entries.read_item(answer_id)
        try:
            step.changes.update_item_content(
                answer_id,
                {"covers": list(turn.covered_by_last_answer)},
                reason=ChangeReason.GENERATED,
                expected_version=int(current["version"]),
            )
            return  # noqa: TRY300 - older than the rule
        except StaleItemError:
            logger.warning(
                "item changed while the step wrote it",
                item=current["key"],
                attempt=attempt + 1,
            )
    raise RunLimitError(
        ErrorCode.ITEM_CONFLICT,
        f"{current['key']} kept changing while the step wrote it",
    )
