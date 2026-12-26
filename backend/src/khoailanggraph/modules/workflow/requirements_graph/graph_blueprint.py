"""The graph of the requirements engineering workflow (version 2), as data.

The 22 nodes and 41 conditional/plain edges below are `definition.v2.json`
as the nodes and the edges that a walk of the graph follows: `__start__ → {planner |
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
typed context of the run, which the walk of a run builds. The blueprint names no graph library:
the walk of a run turns it into the graph that it streams.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph import legacy_routing as routing
from khoailanggraph.modules.workflow.requirements_graph.checkpoints import (
    ask_analysis,
    ask_message,
    ask_personas,
    ask_spec,
    checkpoint_analysis,
    checkpoint_personas,
    checkpoint_plan,
    checkpoint_spec,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.elicitation.rework_elicitation import (
    rework_elicitation_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.analyst import analyst_node
from khoailanggraph.modules.workflow.requirements_graph.nodes.backlog_manager import (
    backlog_manager_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.corpus_builder import (
    corpus_builder_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.intent_router import (
    intent_router_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.interviewer import (
    interviewer_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.persona_agent import (
    persona_agent_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.persona_generator import (
    persona_generator_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.planner import planner_node
from khoailanggraph.modules.workflow.requirements_graph.nodes.requirement_engineer import (
    requirement_engineer_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.stakeholder_miner import (
    stakeholder_miner_node,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.validator import validator_node
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import router_targets

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.workflow.requirements_graph.step.state import REState
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
        NodeFunction,
    )


@dataclass(frozen=True)
class BlueprintNode:
    """A node of the graph: its id in the definition and the function that runs it."""

    id: str
    function: NodeFunction


@dataclass(frozen=True)
class PlainEdge:
    """An edge that is always followed."""

    source: str
    target: str


@dataclass(frozen=True)
class RoutedEdge:
    """The edges that leave a node: `route` reads the state and names the next node, one of
    `targets`."""

    source: str
    route: Callable[[REState], str]
    targets: tuple[str, ...]


@dataclass(frozen=True)
class GraphBlueprint:
    """What a walk of the graph needs to build it: the nodes, the edges that are always followed,
    and the edges that the state chooses between."""

    nodes: tuple[BlueprintNode, ...]
    plain_edges: tuple[PlainEdge, ...]
    routed_edges: tuple[RoutedEdge, ...]


def requirements_blueprint() -> GraphBlueprint:
    """The nodes and the edges of the requirements workflow."""
    nodes = (
        BlueprintNode(node_ids.PLANNER, planner_node),
        BlueprintNode(node_ids.CORPUS_BUILDER, corpus_builder_node),
        BlueprintNode(node_ids.STAKEHOLDER_MINER, stakeholder_miner_node),
        BlueprintNode(node_ids.PERSONA_GENERATOR, persona_generator_node),
        BlueprintNode(node_ids.CHECKPOINT_PLAN, checkpoint_plan),
        BlueprintNode(node_ids.ASK_PERSONAS, ask_personas),
        BlueprintNode(node_ids.CHECKPOINT_PERSONAS, checkpoint_personas),
        BlueprintNode(node_ids.INTERVIEWER, interviewer_node),
        BlueprintNode(node_ids.PERSONA_AGENT, persona_agent_node),
        BlueprintNode(node_ids.ANALYST, analyst_node),
        BlueprintNode(node_ids.REWORK_ELICITATION, rework_elicitation_node),
        BlueprintNode(node_ids.ASK_ANALYSIS, ask_analysis),
        BlueprintNode(node_ids.CHECKPOINT_ANALYSIS, checkpoint_analysis),
        BlueprintNode(node_ids.REQUIREMENT_ENGINEER, requirement_engineer_node),
        BlueprintNode(node_ids.ASK_SPEC, ask_spec),
        BlueprintNode(node_ids.CHECKPOINT_SPEC, checkpoint_spec),
        BlueprintNode(node_ids.BACKLOG_MANAGER, backlog_manager_node),
        BlueprintNode(node_ids.VALIDATOR, validator_node),
        BlueprintNode(node_ids.INTENT_ROUTER, intent_router_node),
        BlueprintNode(node_ids.ASK_MESSAGE, ask_message),
    )
    return GraphBlueprint(
        nodes=nodes,
        plain_edges=(
            PlainEdge(node_ids.CORPUS_BUILDER, node_ids.STAKEHOLDER_MINER),
            PlainEdge(node_ids.STAKEHOLDER_MINER, node_ids.PERSONA_GENERATOR),
            PlainEdge(node_ids.PERSONA_AGENT, node_ids.INTERVIEWER),
            PlainEdge(node_ids.REWORK_ELICITATION, node_ids.INTERVIEWER),
            PlainEdge(node_ids.BACKLOG_MANAGER, node_ids.VALIDATOR),
        ),
        routed_edges=(
            RoutedEdge(node_ids.START, routing.route_start, tuple(node.id for node in nodes)),
            RoutedEdge(
                node_ids.INTENT_ROUTER,
                routing.route_after_intent_router,
                (*router_targets(), node_ids.ASK_MESSAGE, node_ids.END),
            ),
            RoutedEdge(
                node_ids.ASK_MESSAGE,
                routing.route_after_ask_message,
                (node_ids.INTENT_ROUTER, node_ids.END),
            ),
            RoutedEdge(
                node_ids.PLANNER,
                routing.route_after_planner,
                (node_ids.CHECKPOINT_PLAN, node_ids.CORPUS_BUILDER, node_ids.END),
            ),
            RoutedEdge(
                node_ids.CHECKPOINT_PLAN, routing.route_after_plan, (node_ids.PLANNER, node_ids.END)
            ),
            RoutedEdge(
                node_ids.PERSONA_GENERATOR,
                routing.route_after_persona_generator,
                (node_ids.ASK_PERSONAS, node_ids.CHECKPOINT_PERSONAS, node_ids.END),
            ),
            RoutedEdge(
                node_ids.ASK_PERSONAS,
                routing.route_after_ask_personas,
                (node_ids.PERSONA_GENERATOR, node_ids.END),
            ),
            RoutedEdge(
                node_ids.CHECKPOINT_PERSONAS,
                routing.route_after_personas,
                (node_ids.INTERVIEWER, node_ids.ANALYST, node_ids.INTENT_ROUTER, node_ids.END),
            ),
            RoutedEdge(
                node_ids.INTERVIEWER,
                routing.route_after_interviewer,
                (node_ids.PERSONA_AGENT, node_ids.ANALYST, node_ids.END),
            ),
            RoutedEdge(
                node_ids.ANALYST,
                routing.route_after_analyst,
                (node_ids.REWORK_ELICITATION, node_ids.ASK_ANALYSIS, node_ids.END),
            ),
            RoutedEdge(
                node_ids.ASK_ANALYSIS,
                routing.route_after_ask_analysis,
                (node_ids.CHECKPOINT_ANALYSIS, node_ids.END),
            ),
            RoutedEdge(
                node_ids.CHECKPOINT_ANALYSIS,
                routing.route_after_analysis,
                (
                    node_ids.REQUIREMENT_ENGINEER,
                    node_ids.ANALYST,
                    node_ids.REWORK_ELICITATION,
                    node_ids.INTENT_ROUTER,
                    node_ids.END,
                ),
            ),
            RoutedEdge(
                node_ids.REQUIREMENT_ENGINEER,
                routing.route_after_requirement_engineer,
                (node_ids.ASK_SPEC, node_ids.CHECKPOINT_SPEC, node_ids.END),
            ),
            RoutedEdge(
                node_ids.ASK_SPEC,
                routing.route_after_ask_spec,
                (node_ids.REQUIREMENT_ENGINEER, node_ids.END),
            ),
            RoutedEdge(
                node_ids.CHECKPOINT_SPEC,
                routing.route_after_spec,
                (
                    node_ids.BACKLOG_MANAGER,
                    node_ids.REQUIREMENT_ENGINEER,
                    node_ids.INTENT_ROUTER,
                    node_ids.END,
                ),
            ),
            RoutedEdge(
                node_ids.VALIDATOR,
                routing.route_after_validator,
                (node_ids.END, node_ids.REQUIREMENT_ENGINEER),
            ),
        ),
    )
