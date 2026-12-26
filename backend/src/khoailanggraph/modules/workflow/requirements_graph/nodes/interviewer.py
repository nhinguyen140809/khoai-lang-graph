"""The interviewer: asks each persona the questions of the plan, one turn at a time, records what
each answer gave, and closes the interview."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

import structlog

from khoailanggraph.modules.artifacts.domain.content.artifacts.interview_transcript import (
    InterviewStopReason,
    ParticipantRole,
    TranscriptStatus,
)
from khoailanggraph.modules.artifacts.domain.content.items import (
    InterviewMessageContent,
    PersonaContent,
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
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_policy import (
    apply_confidence_policy,
    confidence_policy,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_providers import (
    DecisionProviders,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
    DecisionSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
    DecisionSpec,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.gate_decisions import (
    run_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    kinds,
    node_ids,
    value_lists,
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
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    INTERVIEWER_KEY,
    merge_transcripts,
    participants_of,
    recent_messages,
    set_interview_status,
    transcript_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    log_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
    interviewer_output_for,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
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
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.types.errors import ErrorCode

logger = structlog.get_logger(__name__)


def _role_of(transcript: ArtifactRecord, message: ItemRecord) -> str:
    """The role (`interviewer` or `persona`) of the participant who says a message."""
    speaker = content_of(message, InterviewMessageContent).speaker
    for participant in participants_of(transcript):
        if participant["key"] == speaker:
            return participant["role"]
    return "persona"


def _opening_question(step: ReadingStep) -> str:
    """The first opening question of the elicitation plan; empty when there is none."""
    plan = read_stored_plan(step)
    questions = [] if plan is None else plan.get("opening_questions", [])
    return questions[0] if questions else ""


def _plan_topics(step: ReadingStep) -> list[str]:
    """The topics of the elicitation plan; none when the project has no plan."""
    plan = read_stored_plan(step)
    return [] if plan is None else plan.get("topics", [])


@dataclass(frozen=True)
class _Interview:
    """The persona that is interviewed, and the messages of the interview so far."""

    persona: ItemRecord
    messages: list[ItemRecord]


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
    recent = recent_messages(context, messages)
    turn: InterviewerTurnOutput = invoke(
        roles.INTERVIEWER,
        context,
        interviewer_output_for(
            data_items,
            [] if plan is None else plan.get("topics", []),
            [str(message["key"]) for message in recent],
        ),
        {
            "output_language": run_config.output_language.english_name,
            "plan": plan_lines,
            "coverage": coverage_lines(data_items, messages),
            "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
            "transcript": "\n".join(transcript_lines(persona["key"], recent))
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
        },
        SCHEMA_SAYS_ALL,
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
def interviewer_node(  # noqa: D103, PLR0915, PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    decision_settings = context.element(DecisionSettings)
    decision_providers = context.element(DecisionProviders)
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
            interview = _Interview(persona, messages)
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
        interview = _Interview(persona, messages)
        turn = _ask_interviewer(state, context, step, interview, limit_reached=False)

        # Gate point 1/3 (interview_turn_policy): the decision layer of the run, when on, may
        # stop an interview earlier than the interviewer's own `stop`, never later.
        done_spec = DecisionSpec(
            name="persona_complete",
            kind="noul",
            criteria=(
                "this persona's answers substantially cover the elicitation-plan "
                "topics and information gaps they can speak to; remaining gaps "
                "belong to other personas or later rounds"
            ),
            default=turn.stop,
        )
        profile = content_of(persona, PersonaContent)
        decision_result = run_decision(
            decision_settings,
            context.model_clients,
            "interview_turn_policy",
            {
                "persona": {
                    "key": persona["key"],
                    "name": profile.name,
                    "stakeholder_type": profile.stakeholder_type,
                },
                "transcript": [
                    {
                        "role": _role_of(transcript, entry),
                        "content": content_of(entry, InterviewMessageContent).content,
                    }
                    for entry in recent_messages(context, messages)
                ],
                "plan_topics": _plan_topics(step),
                "turn": turn_no,
                "max_turns": max_turns,
                "llm_stop": turn.stop,
                "llm_question": turn.question,
            },
            [done_spec],
            providers=decision_providers,
        )
        stop = bool(turn.stop)
        if decision_result is not None:
            applied = apply_confidence_policy(
                decision_result, done_spec, turn.stop, confidence_policy(decision_settings)
            )
            verdict = decision_result.value("persona_complete")
            if verdict is not None and applied.is_applied:
                stop = stop or bool(verdict)
            log_decision(
                node_ids.INTERVIEWER,
                "interview_turn_policy",
                decision_result,
                [applied],
                f"persona {persona['key']} llm_stop={turn.stop} final_stop={stop}",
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
