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
from khoailanggraph.modules.workflow.requirements_engineering import node_ids, routing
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
    node_ids.PLANNER,
    node_ids.CORPUS_BUILDER,
    node_ids.STAKEHOLDER_MINER,
    node_ids.PERSONA_GENERATOR,
    node_ids.CHECKPOINT_PLAN,
    node_ids.ASK_PERSONAS,
    node_ids.CHECKPOINT_PERSONAS,
    node_ids.INTERVIEWER,
    node_ids.PERSONA_AGENT,
    node_ids.ANALYST,
    node_ids.REWORK_ELICITATION,
    node_ids.ASK_ANALYSIS,
    node_ids.CHECKPOINT_ANALYSIS,
    node_ids.REQUIREMENT_ENGINEER,
    node_ids.ASK_SPEC,
    node_ids.CHECKPOINT_SPEC,
    node_ids.BACKLOG_MANAGER,
    node_ids.VALIDATOR,
    node_ids.INTENT_ROUTER,
    node_ids.ASK_MESSAGE,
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

    builder.add_node(node_ids.PLANNER, _given_context(planner_node))
    builder.add_node(node_ids.CORPUS_BUILDER, _given_context(corpus_builder_node))
    builder.add_node(node_ids.STAKEHOLDER_MINER, _given_context(stakeholder_miner_node))
    builder.add_node(node_ids.PERSONA_GENERATOR, _given_context(persona_generator_node))
    builder.add_node(node_ids.CHECKPOINT_PLAN, _given_context(checkpoint_plan))
    builder.add_node(node_ids.ASK_PERSONAS, _given_context(ask_personas))
    builder.add_node(node_ids.CHECKPOINT_PERSONAS, _given_context(checkpoint_personas))
    builder.add_node(node_ids.INTERVIEWER, _given_context(interviewer_node))
    builder.add_node(node_ids.PERSONA_AGENT, _given_context(persona_agent_node))
    builder.add_node(node_ids.ANALYST, _given_context(analyst_node))
    builder.add_node(node_ids.REWORK_ELICITATION, _given_context(rework_elicitation_node))
    builder.add_node(node_ids.ASK_ANALYSIS, _given_context(ask_analysis))
    builder.add_node(node_ids.CHECKPOINT_ANALYSIS, _given_context(checkpoint_analysis))
    builder.add_node(node_ids.REQUIREMENT_ENGINEER, _given_context(requirement_engineer_node))
    builder.add_node(node_ids.ASK_SPEC, _given_context(ask_spec))
    builder.add_node(node_ids.CHECKPOINT_SPEC, _given_context(checkpoint_spec))
    builder.add_node(node_ids.BACKLOG_MANAGER, _given_context(backlog_manager_node))
    builder.add_node(node_ids.VALIDATOR, _given_context(validator_node))
    builder.add_node(node_ids.INTENT_ROUTER, _given_context(intent_router_node))
    builder.add_node(node_ids.ASK_MESSAGE, _given_context(ask_message))

    builder.add_conditional_edges(
        START,
        routing.route_start,
        [name for name in NODE_NAMES if name not in {"__start__", "__end__"}],
    )
    builder.add_conditional_edges(
        node_ids.INTENT_ROUTER,
        routing.route_after_intent_router,
        [
            node_ids.PLANNER,
            node_ids.CORPUS_BUILDER,
            node_ids.PERSONA_GENERATOR,
            node_ids.INTERVIEWER,
            node_ids.ANALYST,
            node_ids.REQUIREMENT_ENGINEER,
            node_ids.BACKLOG_MANAGER,
            node_ids.ASK_MESSAGE,
            END,
        ],
    )
    builder.add_conditional_edges(
        node_ids.ASK_MESSAGE, routing.route_after_ask_message, [node_ids.INTENT_ROUTER, END]
    )
    builder.add_conditional_edges(
        node_ids.PLANNER,
        routing.route_after_planner,
        [node_ids.CHECKPOINT_PLAN, node_ids.CORPUS_BUILDER, END],
    )
    builder.add_conditional_edges(
        node_ids.CHECKPOINT_PLAN, routing.route_after_plan, [node_ids.PLANNER, END]
    )
    builder.add_edge(node_ids.CORPUS_BUILDER, node_ids.STAKEHOLDER_MINER)
    builder.add_edge(node_ids.STAKEHOLDER_MINER, node_ids.PERSONA_GENERATOR)
    builder.add_conditional_edges(
        node_ids.PERSONA_GENERATOR,
        routing.route_after_persona_generator,
        [node_ids.ASK_PERSONAS, node_ids.CHECKPOINT_PERSONAS, END],
    )
    builder.add_conditional_edges(
        node_ids.ASK_PERSONAS, routing.route_after_ask_personas, [node_ids.PERSONA_GENERATOR, END]
    )
    builder.add_conditional_edges(
        node_ids.CHECKPOINT_PERSONAS,
        routing.route_after_personas,
        [node_ids.INTERVIEWER, node_ids.ANALYST, node_ids.INTENT_ROUTER, END],
    )
    builder.add_conditional_edges(
        node_ids.INTERVIEWER,
        routing.route_after_interviewer,
        [node_ids.PERSONA_AGENT, node_ids.ANALYST, END],
    )
    builder.add_edge(node_ids.PERSONA_AGENT, node_ids.INTERVIEWER)
    builder.add_conditional_edges(
        node_ids.ANALYST,
        routing.route_after_analyst,
        [node_ids.REWORK_ELICITATION, node_ids.ASK_ANALYSIS, END],
    )
    builder.add_conditional_edges(
        node_ids.ASK_ANALYSIS, routing.route_after_ask_analysis, [node_ids.CHECKPOINT_ANALYSIS, END]
    )
    builder.add_edge(node_ids.REWORK_ELICITATION, node_ids.INTERVIEWER)
    builder.add_conditional_edges(
        node_ids.CHECKPOINT_ANALYSIS,
        routing.route_after_analysis,
        [
            node_ids.REQUIREMENT_ENGINEER,
            node_ids.ANALYST,
            node_ids.REWORK_ELICITATION,
            node_ids.INTENT_ROUTER,
            END,
        ],
    )
    builder.add_conditional_edges(
        node_ids.REQUIREMENT_ENGINEER,
        routing.route_after_requirement_engineer,
        [node_ids.ASK_SPEC, node_ids.CHECKPOINT_SPEC, END],
    )
    builder.add_conditional_edges(
        node_ids.ASK_SPEC, routing.route_after_ask_spec, [node_ids.REQUIREMENT_ENGINEER, END]
    )
    builder.add_conditional_edges(
        node_ids.CHECKPOINT_SPEC,
        routing.route_after_spec,
        [node_ids.BACKLOG_MANAGER, node_ids.REQUIREMENT_ENGINEER, node_ids.INTENT_ROUTER, END],
    )
    builder.add_edge(node_ids.BACKLOG_MANAGER, node_ids.VALIDATOR)
    builder.add_conditional_edges(
        node_ids.VALIDATOR,
        routing.route_after_validator,
        [END, node_ids.REQUIREMENT_ENGINEER],
    )
    return builder.compile(checkpointer=checkpointer)
