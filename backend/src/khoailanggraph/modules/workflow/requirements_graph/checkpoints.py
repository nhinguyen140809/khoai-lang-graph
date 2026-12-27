"""The checkpoint nodes of the workflow: where the user reviews a document or answers questions.

Each checkpoint is built from its node in the definition (HITL per the v1 option keys: approval or
feedback). It asks the user through the run, which stops until the user answers, and goes on with
the decision to the node that the chosen option leads to.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.ports import ArtifactRef, DecisionRequest
from khoailanggraph.modules.workflow.domain.checkpoint_purpose import CheckpointPurpose
from khoailanggraph.modules.workflow.requirements_graph.decided_review import (
    AnsweredReview,
    update_of_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
    checkpoint_purpose,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    user_decisions,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.planner import (
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_graph.step import review
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        NodeDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
        AskedQuestion,
        CheckpointReview,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        CheckpointOutcome,
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
        NodeFunction,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId


def _questions_to_ask(spec: NodeDefinition, state: REState) -> list[AskedQuestion]:
    """The questions of an `ask` checkpoint, which the agent chose.

    They are in the brief that an agent wrote for the review that follows (`asks_before`), or, with
    no review after it, in the brief written for the checkpoint itself."""
    brief = state.get("review_briefs", {}).get(
        latest_definition().graph.question_brief_key(spec["id"])
    )
    asking: NodeDefinition = {**spec, "agent_questions": True}
    return review.checkpoint_review(asking, brief)["questions"]


def make_checkpoint(
    node_id: NodeId,
    artifact_kind: ArtifactKind,
) -> NodeFunction:
    """Build one human-review checkpoint node from the definition's node.

    When the checkpoint is off (not in `run_config.review_checkpoints`, what experiment runs use)
    the default option is taken at once: the outcome is recorded as automatic and the artifacts
    under review turn approved when that option approves. When it is on, the node asks the user
    and the run stops until the user answers; no process stays alive while the user thinks. The
    step then runs again from the state the graph kept, and goes on with the decision.
    """
    spec = latest_definition().graph.nodes()[node_id]
    options = list(spec.get("options", []))

    @safe_node(node_id)
    def node(
        state: REState,
        context: RunContext,
        step: StepContext,
    ) -> REStateUpdate:
        # A checkpoint sits on a plain edge in places (checkpoint_plan right after the
        # planner), so a failure earlier in the chain must not become a wait for the user.
        if stop_prior_failure(state):
            return {}
        run_config = step.run_config
        records = [
            record
            for kind in spec.get("review_artifact_kinds", [artifact_kind])
            if (record := step.entries.read_artifact(step.project_id, ArtifactKind(kind)))
            is not None
        ]
        review_artifacts = [
            ArtifactRef(
                artifact_id=record["artifact_id"],
                kind=record["kind"],
                title=record["title"],
                version=record["version"],
            )
            for record in records
        ]
        if node_id in run_config.review_checkpoints:
            if checkpoint_purpose(spec) is CheckpointPurpose.ASK:
                questions = _questions_to_ask(spec, state)
                if not questions:
                    # Nothing to ask: the run goes on at once, without a pause that has no point.
                    return {"checkpoint_outcomes": [review.unasked_outcome(node_id)]}
                asked: CheckpointReview = {
                    **review.checkpoint_review(spec, None),
                    "questions": questions,
                }
            else:
                asked = review.checkpoint_review(spec, state.get("review_briefs", {}).get(node_id))
            decision = user_decisions(context).decision_on(
                DecisionRequest(
                    node=node_id,
                    prompt=asked["prompt"],
                    options=[dict(option) for option in asked["options"]],
                    questions=[dict(question) for question in asked["questions"]],
                    review_artifacts=[dict(ref) for ref in review_artifacts],
                )
            )
            reviewed = tuple(record["artifact_id"] for record in records)
            return update_of_decision(
                state, context, step, AnsweredReview(node_id, asked, decision, reviewed)
            )

        chosen = next((option for option in options if option["is_default"]), None)
        outcome: CheckpointOutcome = {
            "node": node_id,
            "option": "" if chosen is None else chosen["key"],
            "feedback": "",
            "automatic": True,
            # A checkpoint with no document under review has nothing to answer yet, so the
            # record does not show a default that nobody could have given.
            "silent": not records,
        }
        if chosen is not None and chosen["approves"]:
            for record in records:
                step.changes.approve_artifact(record["artifact_id"])
        return {"checkpoint_outcomes": [outcome]}

    return node


checkpoint_plan = make_checkpoint(node_ids.CHECKPOINT_PLAN, kinds.ELICITATION_PLAN)
ask_personas = make_checkpoint(node_ids.ASK_PERSONAS, kinds.PERSONA_CATALOG)
ask_analysis = make_checkpoint(node_ids.ASK_ANALYSIS, kinds.REQUIREMENTS_ANALYSIS)
ask_spec = make_checkpoint(node_ids.ASK_SPEC, kinds.REQUIREMENT_SPECIFICATION)
ask_message = make_checkpoint(node_ids.ASK_MESSAGE, kinds.ELICITATION_PLAN)
checkpoint_personas = make_checkpoint(node_ids.CHECKPOINT_PERSONAS, kinds.PERSONA_CATALOG)
checkpoint_analysis = make_checkpoint(node_ids.CHECKPOINT_ANALYSIS, kinds.REQUIREMENTS_ANALYSIS)
checkpoint_spec = make_checkpoint(node_ids.CHECKPOINT_SPEC, kinds.REQUIREMENT_SPECIFICATION)
