"""The planner: the elicitation plan of the project, after the questions it may ask the user about
the idea. The research and the personas read the plan through `plan_terms`."""

import json

from khoailanggraph.modules.workflow.application.ports import ArtifactRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    definition_of_run,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    stored_plan_of,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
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
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    AskingLoop,
    hand_in_after_asking,
    works_with_tools,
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
    """Plan the elicitation. A planner that works with tools reads what the user decided and asks
    the user what the idea leaves open before it hands in the plan; otherwise it writes the plan
    in one call."""
    known = _planner_context(state, step)
    run_definition = definition_of_run(context.element(WorkflowVersion).number)
    if works_with_tools(run_definition, roles.PLANNER):
        sections = {**known, "task": PLANNER_PLAN_WITH_TOOLS_TASK}
        plan = hand_in_after_asking(context, step, run_definition, PLANNER_LOOP, sections)
    else:
        plan = invoke(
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
    return {"elicitation_plan": created}


PLANNER_PLAN_TASK = load_text(GRAPH_PACKAGE, "_planner_plan", 1)

PLANNER_PLAN_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_planner_plan_with_tools", 1)

PLANNER_LOOP = AskingLoop(roles.PLANNER, node_ids.PLANNER, PlannerOutput)


def _planner_context(state: REState, step: StepContext) -> dict[str, str]:
    """What the planner reads: the idea, what the user asked to change when the plan is made
    again, and the plan that exists."""
    record = step.entries.read_artifact(step.project_id, kinds.ELICITATION_PLAN)
    return {
        "output_language": step.run_config.output_language.english_name,
        "intent": state["initial_intent"],
        "directive": step.brief.instruction(),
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

    The research stage sits on plain edges (`planner -> corpus_builder`,
    `corpus_builder -> stakeholder_miner -> persona_generator`), and
    conditional routing reads `status` only at routing points — so without
    this guard, a failed node's plain successors still execute and their
    own surface error would overwrite the root cause's.
    """
    return state.get("status") == RunStatus.FAILED
