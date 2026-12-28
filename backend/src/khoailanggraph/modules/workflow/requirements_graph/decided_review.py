"""What a checkpoint does with the decision of the user: the outcome it records, the documents the
user approved, and the rework the user asked for."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.run_context import WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.definition.checkpoint_options import (
    OTHER_OPTION,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    directive_sink,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node
from khoailanggraph.modules.workflow.requirements_graph.step import review
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
    question_answers_of,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
    checked_state,
)
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import UserDecision
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
        CheckpointReview,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class AnsweredReview:
    """A checkpoint that the user answered: what it asked, the decision of the user, and the
    documents under review."""

    node: NodeId
    asked: CheckpointReview
    decision: UserDecision
    reviewed: tuple[str, ...]


def update_of_decision(
    state: REState, context: RunContext, step: StepContext, answered: AnsweredReview
) -> REStateUpdate:
    """The update of a checkpoint that the user answered. An option that approves approves the
    documents under review; another option, but the one that says something else, is a rework
    of the node it leads to. The words of the user for something else are a message of the
    thread, which the intent router reads."""
    node, asked, decision = answered.node, answered.asked, answered.decision
    outcome = review.answered_outcome(
        node,
        decision.option,
        decision.feedback,
        asked["questions"],
        question_answers_of(decision.answers),
    )
    update: REStateUpdate = {"checkpoint_outcomes": [outcome]}
    feedback = outcome["feedback"]
    if feedback:
        update["human_feedback"] = [feedback]
    chosen = next((option for option in asked["options"] if option["key"] == decision.option), None)
    approves = chosen is not None and chosen["approves"]
    if approves:
        for artifact_id in answered.reviewed:
            step.changes.approve_artifact(artifact_id)
    version = context.element(WorkflowVersion).number
    after = checked_state(
        {**state, "checkpoint_outcomes": [*state["checkpoint_outcomes"], outcome]}
    )
    target = next_node(node, after, version)
    if decision.option and decision.option != OTHER_OPTION and not approves:
        label = chosen["label"] if chosen is not None else decision.option
        directive = directive_sink(context).create_directive(
            context.run_id,
            DirectiveKind.REWORK,
            target_node=target,
            source=DirectiveSource.REVIEW_FEEDBACK,
            iteration=int(state["iteration_count"]),
            instruction=feedback or label,
            items=[],
            decision_id=decision.decision_id,
        )
        update["rework_directives"] = [directive]
    return update
