"""Routing functions of the conditional edges of `definition.v2.json` (§2.1).

Only these read `checkpoint_outcomes`, `pending_messages`, `routed_target`,
and `status` to pick the next node — so the option of a checkpoint decides the
very edge the workflow definition names, the guard closes a still-failing run
at max_iterations, and every error drains to the graph exit. Every other
state field is written by nodes only; to stay pure, none of these functions
touches the store or a model.
"""

from collections.abc import Callable

from langgraph.graph import END

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.workflow.domain.node_id import NodeId
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    AnalystVerdict,
    REState,
)
from khoailanggraph.shared.kernel.run_status import RunStatus


def _latest_outcome(state: REState, node_id: NodeId) -> str:
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == node_id:
            return str(outcome["option"])
    return ""


def _status(state: REState) -> str:
    return str(state.get("status", ""))


def route_error(state: REState) -> str:
    """Every router's first clause: a failed node, and a checkpoint that waits for the user,
    drain to the graph exit; the executor decides what happens next."""
    return END if _status(state) in {"failed", "interrupted"} else ""


def router_targets() -> list[NodeId]:
    """The steps that the intent router may send a message to: the agents that its edges lead to
    in the definition."""
    graph = latest_definition().graph
    agents = graph.agent_nodes()
    return [
        edge["target"]
        for edge in graph.edges()
        if edge["source"] == node_ids.INTENT_ROUTER and edge["target"] in agents
    ]


def route_start(state: REState) -> str:
    """`__start__ -> intent_router`: every run begins by reading the message it starts with, which
    says that it got the message and what happens next. A walk that continues a run (a resume, a
    retry, a delivered message) names its node in `start_at`."""
    if state.get("start_at"):
        return str(state["start_at"])
    return node_ids.INTENT_ROUTER


# The answer of a review that none of its options say: the words of the user go to the intent
# router as a message, and it decides which step does the work again.
OTHER_OPTION = "other"


def route_after_personas(state: REState) -> str:
    """`checkpoint_personas -> {interviewer, analyst, intent_router}`: the interviews start when the
    interviewees are approved, or the analysis when all of them were interviewed before a revision;
    something else goes to the intent router."""
    if route_error(state):
        return route_error(state)
    if _latest_outcome(state, node_ids.CHECKPOINT_PERSONAS) == OTHER_OPTION:
        return node_ids.INTENT_ROUTER
    return node_ids.ANALYST if orchestrator.interviews_complete(state) else node_ids.INTERVIEWER


def route_after_interviewer(state: REState) -> str:
    """A fresh turn → persona_agent; the terminal flag → analyst."""
    if route_error(state):
        return route_error(state)
    if orchestrator.interviews_complete(state):
        return node_ids.ANALYST
    return node_ids.PERSONA_AGENT


def route_after_analyst(state: REState) -> str:
    """`analyst → rework_elicitation | checkpoint_analysis` (§2.1): only the
    analyst's open-and-unresolvable conflicts stop the flow — the prototype's
    self-trigger, now keyed to v1's artifacts (heuristic until §C.6)."""
    if route_error(state):
        return route_error(state)
    if state.get("response_analyst_status") == AnalystVerdict.NEEDS_INTERVIEWS:
        return node_ids.REWORK_ELICITATION
    return node_ids.ASK_ANALYSIS


def route_after_analysis(state: REState) -> str:
    """`checkpoint_analysis` goes to the next stage, back to the analyst or the interviews, or,
    for something else, to the intent router."""
    if route_error(state):
        return route_error(state)
    option = _latest_outcome(state, node_ids.CHECKPOINT_ANALYSIS)
    if option == OTHER_OPTION:
        return node_ids.INTENT_ROUTER
    if option == "reject_reanalyse":  # noqa: PLR2004 - older than the rule
        return node_ids.ANALYST
    if option == "reject_reinterview":  # noqa: PLR2004 - older than the rule
        return node_ids.REWORK_ELICITATION
    return node_ids.REQUIREMENT_ENGINEER


def route_after_spec(state: REState) -> str:
    """`checkpoint_spec → {backlog_manager, requirement_engineer}`."""
    if route_error(state):
        return route_error(state)
    option = _latest_outcome(state, node_ids.CHECKPOINT_SPEC)
    if option == OTHER_OPTION:
        return node_ids.INTENT_ROUTER
    if option == "not_ok":  # noqa: PLR2004 - older than the rule
        return node_ids.REQUIREMENT_ENGINEER
    return node_ids.BACKLOG_MANAGER


def route_after_validator(state: REState) -> str:
    """`validator → {__end__ (pass or guard), requirement_engineer (fail)}`."""
    if route_error(state):
        return route_error(state)
    if state.get("status") == RunStatus.SUCCEEDED:
        return END
    if state.get("response_validator_status") == ValidationVerdict.FAIL:
        return node_ids.REQUIREMENT_ENGINEER
    return END


def route_after_intent_router(state: REState) -> str:
    """The told targets of the definition: one of the agent stages."""
    if route_error(state):
        return route_error(state)
    target = str(state.get("routed_target", ""))
    allowed = set(router_targets())
    if target == node_ids.ASK_MESSAGE:
        return node_ids.ASK_MESSAGE
    return target if target in allowed else node_ids.ANALYST


def _route_after_author(ask_node: NodeId, written: NodeId) -> Callable[[REState], str]:
    """The route of an agent that asks before it writes: a round that left questions goes to the
    checkpoint that asks them, and the agent comes back to write; a round that wrote its document
    goes on to `written`."""
    brief = latest_definition().graph.question_brief_key(ask_node)

    def route(state: REState) -> str:
        if route_error(state):
            return route_error(state)
        waiting = state.get("review_briefs", {}).get(brief, {}).get("questions")
        return ask_node if waiting else written

    return route


def _back_to(author: str) -> Callable[[REState], str]:
    """The route of a checkpoint that asks before a document is written: after the answers, back
    to the agent that asked, which writes it with them."""

    def route(state: REState) -> str:
        return route_error(state) or author

    return route


def _route_after_ask(review_node: str) -> Callable[[REState], str]:
    """The route of an `ask` checkpoint that comes after a document: on to the review it precedes,
    with the answers for the agents after it."""

    def route(state: REState) -> str:
        return route_error(state) or review_node

    return route


route_after_planner = _route_after_author(node_ids.CHECKPOINT_PLAN, node_ids.CORPUS_BUILDER)
route_after_plan = _back_to(node_ids.PLANNER)
route_after_persona_generator = _route_after_author(
    node_ids.ASK_PERSONAS, node_ids.CHECKPOINT_PERSONAS
)
route_after_ask_personas = _back_to(node_ids.PERSONA_GENERATOR)
# The questions of the analyst are about what the specification settles, so their answers go on
# to the requirement engineer and never back to the analyst.
route_after_ask_analysis = _route_after_ask(node_ids.CHECKPOINT_ANALYSIS)
route_after_requirement_engineer = _route_after_author(node_ids.ASK_SPEC, node_ids.CHECKPOINT_SPEC)
route_after_ask_spec = _back_to(node_ids.REQUIREMENT_ENGINEER)
route_after_ask_message = _route_after_ask(node_ids.INTENT_ROUTER)


CHECKPOINT_ROUTES = {
    node_ids.CHECKPOINT_PLAN: route_after_plan,
    node_ids.ASK_PERSONAS: route_after_ask_personas,
    node_ids.ASK_ANALYSIS: route_after_ask_analysis,
    node_ids.ASK_SPEC: route_after_ask_spec,
    node_ids.ASK_MESSAGE: route_after_ask_message,
    node_ids.CHECKPOINT_PERSONAS: route_after_personas,
    node_ids.CHECKPOINT_ANALYSIS: route_after_analysis,
    node_ids.CHECKPOINT_SPEC: route_after_spec,
}


def next_after_checkpoint(node_id: NodeId, state: REState) -> NodeId:
    """The node the workflow continues at once a checkpoint holds its outcome: the edge the chosen
    option names; the end of the walk when the state is failed."""
    return NodeId(CHECKPOINT_ROUTES[node_id](state))
