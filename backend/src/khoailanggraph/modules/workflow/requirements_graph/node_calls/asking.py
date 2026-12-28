"""How an agent asks the user before it writes its document, and the review brief it leaves for the
checkpoint after it."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    QuestionsOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.step import review
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
    ReviewBrief,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.agents.context import SectionText
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
        ReviewBriefOutput,
    )


def review_for(state: REState, checkpoint: NodeId, output: object) -> REStateUpdate:
    """The state update that keeps what a node wrote for the review after it.

    The brief replaces whatever an earlier round left for that checkpoint, the questions asked
    before the draft included, so that the review reads only what the draft under it says."""
    briefs = dict(state.get("review_briefs", {}).items())
    briefs.pop(checkpoint, None)
    review_output: ReviewBriefOutput | None = getattr(output, "review", None)
    if review_output is not None:
        briefs[checkpoint] = review_output.brief()
    return {"review_briefs": briefs}


def _may_ask(state: REState, step: ReadingStep, ask_node: NodeId) -> bool:
    """Whether an agent starts by asking: the checkpoint that asks is on for the run and has no
    outcome in it yet. It gets one when the user answers, or when the agent finds nothing to ask,
    so an agent that comes back after a rework does not weigh the same questions again."""
    settled = any(outcome["node"] == ask_node for outcome in state.get("checkpoint_outcomes", []))
    return ask_node in step.run_config.review_checkpoints and not settled


def with_questions(
    state: REState, ask_node: NodeId, questions: Sequence[BaseModel]
) -> dict[NodeId, ReviewBrief]:
    """The review briefs with the questions that `ask_node` asks, replacing any left by an earlier
    round."""
    asked: ReviewBrief = {"questions": [question.model_dump(mode="json") for question in questions]}
    return {
        **state.get("review_briefs", {}),
        latest_definition().graph.question_brief_key(ask_node): asked,
    }


@dataclass(frozen=True)
class AskFirst:
    """How an agent asks before it writes its document: the role, the checkpoint that puts the
    questions to the user, the output of the questions, and the task of that round."""

    role: AgentRole
    ask_node: NodeId
    schema: type[QuestionsOutput]
    task: str


@dataclass(frozen=True)
class AskRound:
    """What came of the round in which an agent may ask: the state update it leaves, and whether
    the agent waits for the answers before it writes."""

    update: REStateUpdate
    waits: bool


def ask_before_writing(
    state: REState,
    context: RunContext,
    step: ReadingStep,
    asks: AskFirst,
    inputs: Mapping[str, SectionText],
) -> AskRound:
    """Let the agent ask before it writes its draft. With questions, the update sends them to the
    checkpoint of the agent; with none, it records that there was nothing to ask, and the agent
    writes at once, as it does when it may not ask.

    Asking first means that the draft the user reviews already follows the answers, and that no
    draft is written twice. The call is small: it returns questions, not the document."""
    if not _may_ask(state, step, asks.ask_node):
        return AskRound({}, waits=False)
    asked = invoke(asks.role, context, asks.schema, {**inputs, "task": asks.task}, SCHEMA_SAYS_ALL)
    tell_user(context, step, asked)
    if not asked.questions:
        nothing = review.unasked_outcome(asks.ask_node)
        return AskRound({"checkpoint_outcomes": [nothing]}, waits=False)
    briefs = with_questions(state, asks.ask_node, asked.questions)
    return AskRound({"review_briefs": briefs}, waits=True)
