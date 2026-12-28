"""The planner: the elicitation plan of the project, after the questions it may ask about the idea.
The research and the personas read the plan through `plan_terms`."""

import json

from khoailanggraph.modules.workflow.application.ports import ArtifactRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    stored_plan_of,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import (
    AskFirst,
    ask_before_writing,
    with_questions,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    PlannerQuestionsOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    PlannerOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.step.single_artifacts import (
    write_single_artifact,
)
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
from khoailanggraph.shared.files.prompt_files import load_text
from khoailanggraph.shared.kernel.run_status import RunStatus


@safe_node(node_ids.PLANNER)
def planner_node(
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """Plan the elicitation, in one or two rounds.

    A round first asks whether what the planner knows (the idea, what the user asked to change
    and the plan that exists) leaves open something that would change the plan. With questions,
    the round ends there: the checkpoint asks them and the planner comes back, with the answers
    as a part of the idea, to write the plan. With none, or when that checkpoint is off, the plan
    is written at once."""
    known = _planner_context(state, step)
    asked = ask_before_writing(state, context, step, PLANNER_ASKS, known)
    if asked.waits:
        return asked.update
    plan: PlannerOutput = invoke(
        roles.PLANNER,
        context,
        PlannerOutput,
        {**known, "task": PLANNER_PLAN_TASK},
        SCHEMA_SAYS_ALL,
    )
    created = write_single_artifact(
        step,
        step.project_id,
        kinds.ELICITATION_PLAN,
        title="Interview plan",
        content=plan.model_dump(mode="json", exclude={"report", "notes", "summary", "agent_notes"}),
        summary=plan.summary,
    )
    tell_user(context, step, plan)
    # Nothing waits to be asked any more: a later planning round must not ask what is settled.
    update: REStateUpdate = {
        "elicitation_plan": created,
        "review_briefs": with_questions(state, node_ids.CHECKPOINT_PLAN, []),
    }
    return asked.update | update


PLANNER_CLARIFY_TASK = load_text(GRAPH_PACKAGE, "_planner_questions", 1)

PLANNER_PLAN_TASK = load_text(GRAPH_PACKAGE, "_planner_plan", 1)

PLANNER_ASKS = AskFirst(
    roles.PLANNER, node_ids.CHECKPOINT_PLAN, PlannerQuestionsOutput, PLANNER_CLARIFY_TASK
)


def _planner_context(state: REState, step: StepContext) -> dict[str, str]:
    """What the planner reads in every round: the idea, what the user asked to change when the
    plan is made again and what they already decided, and the plan that exists."""
    record = step.entries.read_artifact(step.project_id, kinds.ELICITATION_PLAN)
    return {
        "output_language": step.run_config.output_language.english_name,
        "intent": state["initial_intent"],
        "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_PLAN)),
        "current_plan": "(none yet)"
        if record is None
        else json.dumps(record["content"], ensure_ascii=False),
    }


def plan_terms(step: ReadingStep) -> tuple[ArtifactRecord | None, list[str], list[str]]:
    """The plan record with its topics and stakeholder types, if the plan exists."""
    plan_record = step.entries.read_artifact(step.project_id, kinds.ELICITATION_PLAN)
    if plan_record is None:
        return None, [], []
    plan = stored_plan_of(plan_record["content"])
    return plan_record, plan.get("topics", []), plan.get("stakeholder_types", [])


def stop_prior_failure(state: REState) -> bool:
    """True when a node earlier in the plain-edge chain already failed.

    The research stage sits on plain edges (`checkpoint_plan -> planner`,
    `corpus_builder -> stakeholder_miner -> persona_generator`), and
    conditional routing reads `status` only at routing points — so without
    this guard, a failed node's plain successors still execute and their
    own surface error would overwrite the root cause's.
    """
    return state.get("status") == RunStatus.FAILED
