"""The gate of the decision layer after a turn of the interviewer: when the decision layer of the
run is on, it may end an interview earlier than the interviewer's own `stop`, never later."""

from khoailanggraph.modules.artifacts.domain.content.items import (
    InterviewMessageContent,
    PersonaContent,
)
from khoailanggraph.modules.workflow.application.ports import ArtifactRecord, ItemRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext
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
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    participants_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import log_decision
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import ReadingStep

POLICY = "interview_turn_policy"


def interview_stops(  # noqa: PLR0913 - what the gate reads of the turn
    context: RunContext,
    step: ReadingStep,
    *,
    persona: ItemRecord,
    transcript: ArtifactRecord,
    read_messages: list[ItemRecord],
    turn: InterviewerTurnOutput,
    turn_no: int,
) -> bool:
    """Whether the interview of `persona` ends after this turn: when the interviewer stopped it,
    or when the decision layer judged with enough confidence that the persona has said what it
    can. `read_messages` are the messages that the interviewer read word for word."""
    settings = context.element(DecisionSettings)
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
    plan = read_stored_plan(step)
    decision_result = run_decision(
        settings,
        context.model_clients,
        POLICY,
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
                for entry in read_messages
            ],
            "plan_topics": [] if plan is None else plan.get("topics", []),
            "turn": turn_no,
            "max_turns": step.run_config.parameters.max_turns,
            "llm_stop": turn.stop,
            "llm_question": turn.question,
        },
        [done_spec],
        providers=context.element(DecisionProviders),
    )
    stop = bool(turn.stop)
    if decision_result is None:
        return stop
    applied = apply_confidence_policy(
        decision_result, done_spec, turn.stop, confidence_policy(settings)
    )
    verdict = decision_result.value("persona_complete")
    if verdict is not None and applied.is_applied:
        stop = stop or bool(verdict)
    log_decision(
        node_ids.INTERVIEWER,
        POLICY,
        decision_result,
        [applied],
        f"persona {persona['key']} llm_stop={turn.stop} final_stop={stop}",
    )
    return stop


def _role_of(transcript: ArtifactRecord, message: ItemRecord) -> str:
    """The role (`interviewer` or `persona`) of the participant who says a message."""
    speaker = content_of(message, InterviewMessageContent).speaker
    for participant in participants_of(transcript):
        if participant["key"] == speaker:
            return participant["role"]
    return "persona"
