"""Graph assembly of the requirements engineering workflow (version 2).

The 22 nodes and 41 conditional/plain edges below are `definition.v2.json`
mapped onto LangGraph under the §2.1 mapping: `__start__ → {planner |
intent_router}`, the plan questions of the checkpoint that asks them, the
research stage of the evidence-grounded persona pipeline
(`planner ⇄ checkpoint_plan, planner → corpus_builder → stakeholder_miner →
persona_generator`, the MAJ-EVAL mechanism of arXiv:2507.21028), the interview
loop under the in-node orchestrator, the analyst with the rework control node,
the v1 checkpoint options on the conditional edges that carry their keys, the
questions that the persona generator and the requirement engineer ask before they
write (`ask_personas` and `ask_spec`, as the planner asks at `checkpoint_plan`), and
the iteration guard on the validator (a still-failing run closes at
`max_iterations`; it never fails).

Checkpoint prompts and their options are read from the definition — not
re-declared in Python — and the graph runs without the API: agents get their
chat model from `llm` by role, and the sinks and the tools of the run arrive as the
typed context of the run, which the walk of a run builds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from langgraph.graph import END, START, StateGraph

from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_engineering import routing
from khoailanggraph.modules.workflow.requirements_engineering.checkpoints import (
    ask_analysis,
    ask_message,
    ask_personas,
    ask_spec,
    checkpoint_analysis,
    checkpoint_personas,
    checkpoint_plan,
    checkpoint_spec,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.analyst import analyst_node
from khoailanggraph.modules.workflow.requirements_engineering.nodes.backlog_manager import (
    backlog_manager_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.corpus_builder import (
    corpus_builder_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.intent_router import (
    intent_router_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.interviewer import (
    interviewer_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.persona_agent import (
    persona_agent_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.persona_generator import (
    persona_generator_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.planner import planner_node
from khoailanggraph.modules.workflow.requirements_engineering.nodes.requirement_engineer import (
    requirement_engineer_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.rework_elicitation import (
    rework_elicitation_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.stakeholder_miner import (
    stakeholder_miner_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.validator import validator_node
from khoailanggraph.modules.workflow.requirements_engineering.state import REState

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langgraph.checkpoint.base import BaseCheckpointSaver
    from langgraph.graph.state import CompiledStateGraph
    from langgraph.runtime import Runtime

    from khoailanggraph.modules.workflow.requirements_engineering.step import NodeFn


class GraphNode(Protocol):
    """A node as the graph calls it, with the runtime of the run."""

    def __call__(self, state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        """The update of the state that the node returns."""
        ...


NODE_NAMES = (
    "__start__",
    "planner",
    "corpus_builder",
    "stakeholder_miner",
    "persona_generator",
    "checkpoint_plan",
    "ask_personas",
    "checkpoint_personas",
    "interviewer",
    "persona_agent",
    "analyst",
    "rework_elicitation",
    "ask_analysis",
    "checkpoint_analysis",
    "requirement_engineer",
    "ask_spec",
    "checkpoint_spec",
    "backlog_manager",
    "validator",
    "intent_router",
    "ask_message",
    "__end__",
)


# The compiled graph of the workflow, as the walk of a run drives it.
type REGraph = CompiledStateGraph[REState, RunContext]


def _given_context(node: NodeFn) -> GraphNode:
    """The node as the graph calls it: the context of the run comes from the runtime, so that no
    node needs to know LangGraph."""

    def run(state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        return node(state, runtime.context)

    return run


def build_re_graph(  # noqa: PLR0915 - older than the rule
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> REGraph:
    """Assemble and compile the workflow graph, with an optional checkpointer."""
    builder = StateGraph(REState, context_schema=RunContext)

    builder.add_node("planner", _given_context(planner_node))
    builder.add_node("corpus_builder", _given_context(corpus_builder_node))
    builder.add_node("stakeholder_miner", _given_context(stakeholder_miner_node))
    builder.add_node("persona_generator", _given_context(persona_generator_node))
    builder.add_node("checkpoint_plan", _given_context(checkpoint_plan))
    builder.add_node("ask_personas", _given_context(ask_personas))
    builder.add_node("checkpoint_personas", _given_context(checkpoint_personas))
    builder.add_node("interviewer", _given_context(interviewer_node))
    builder.add_node("persona_agent", _given_context(persona_agent_node))
    builder.add_node("analyst", _given_context(analyst_node))
    builder.add_node("rework_elicitation", _given_context(rework_elicitation_node))
    builder.add_node("ask_analysis", _given_context(ask_analysis))
    builder.add_node("checkpoint_analysis", _given_context(checkpoint_analysis))
    builder.add_node("requirement_engineer", _given_context(requirement_engineer_node))
    builder.add_node("ask_spec", _given_context(ask_spec))
    builder.add_node("checkpoint_spec", _given_context(checkpoint_spec))
    builder.add_node("backlog_manager", _given_context(backlog_manager_node))
    builder.add_node("validator", _given_context(validator_node))
    builder.add_node("intent_router", _given_context(intent_router_node))
    builder.add_node("ask_message", _given_context(ask_message))

    builder.add_conditional_edges(
        START,
        routing.route_start,
        [name for name in NODE_NAMES if name not in {"__start__", "__end__"}],
    )
    builder.add_conditional_edges(
        "intent_router",
        routing.route_after_intent_router,
        [
            "planner",
            "corpus_builder",
            "persona_generator",
            "interviewer",
            "analyst",
            "requirement_engineer",
            "backlog_manager",
            "ask_message",
            END,
        ],
    )
    builder.add_conditional_edges(
        "ask_message", routing.route_after_ask_message, ["intent_router", END]
    )
    builder.add_conditional_edges(
        "planner", routing.route_after_planner, ["checkpoint_plan", "corpus_builder", END]
    )
    builder.add_conditional_edges("checkpoint_plan", routing.route_after_plan, ["planner", END])
    builder.add_edge("corpus_builder", "stakeholder_miner")
    builder.add_edge("stakeholder_miner", "persona_generator")
    builder.add_conditional_edges(
        "persona_generator",
        routing.route_after_persona_generator,
        ["ask_personas", "checkpoint_personas", END],
    )
    builder.add_conditional_edges(
        "ask_personas", routing.route_after_ask_personas, ["persona_generator", END]
    )
    builder.add_conditional_edges(
        "checkpoint_personas",
        routing.route_after_personas,
        ["interviewer", "analyst", "intent_router", END],
    )
    builder.add_conditional_edges(
        "interviewer",
        routing.route_after_interviewer,
        ["persona_agent", "analyst", END],
    )
    builder.add_edge("persona_agent", "interviewer")
    builder.add_conditional_edges(
        "analyst",
        routing.route_after_analyst,
        ["rework_elicitation", "ask_analysis", END],
    )
    builder.add_conditional_edges(
        "ask_analysis", routing.route_after_ask_analysis, ["checkpoint_analysis", END]
    )
    builder.add_edge("rework_elicitation", "interviewer")
    builder.add_conditional_edges(
        "checkpoint_analysis",
        routing.route_after_analysis,
        ["requirement_engineer", "analyst", "rework_elicitation", "intent_router", END],
    )
    builder.add_conditional_edges(
        "requirement_engineer",
        routing.route_after_requirement_engineer,
        ["ask_spec", "checkpoint_spec", END],
    )
    builder.add_conditional_edges(
        "ask_spec", routing.route_after_ask_spec, ["requirement_engineer", END]
    )
    builder.add_conditional_edges(
        "checkpoint_spec",
        routing.route_after_spec,
        ["backlog_manager", "requirement_engineer", "intent_router", END],
    )
    builder.add_edge("backlog_manager", "validator")
    builder.add_conditional_edges(
        "validator",
        routing.route_after_validator,
        [END, "requirement_engineer"],
    )
    return builder.compile(checkpointer=checkpointer)
