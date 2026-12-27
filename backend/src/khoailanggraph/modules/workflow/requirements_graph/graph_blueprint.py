"""The graph of the requirements engineering workflow, as data: the node functions that the code
registers, and the nodes and edges that the latest definition lists.

The definition decides which node follows which, under which condition and within which limit; the
code only names the function of each node and the conditions that the definition may use. The
blueprint names no graph library: the walk of a run turns it into the graph that it streams.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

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
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node_in

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
        DefinitionGraph,
    )
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import REState, REStateUpdate
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
        NodeFunction,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class BlueprintNode:
    """A node of the graph: its id in the definition and the function that runs it."""

    id: str
    function: NodeFunction
    # Whether a run of the node is a step of the run; the safe point is not.
    is_step: bool = True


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

    def source_into(self, target: str, state: REState) -> str | None:
        """A node whose edges lead to `target` for `state`: a walk that kept `state` as written
        by it runs `target` next. None when no edge leads there for this state."""
        for edge in self.plain_edges:
            if edge.target == target:
                return edge.source
        for routed in self.routed_edges:
            if target not in routed.targets:
                continue
            try:
                if routed.route(state) == target:
                    return routed.source
            except LookupError:
                # No edge of the source is open for this state.
                continue
        return None


# The function of every node of the definition that runs code, by its id.
NODE_FUNCTIONS: dict[NodeId, NodeFunction] = {
    node_ids.PLANNER: planner_node,
    node_ids.CORPUS_BUILDER: corpus_builder_node,
    node_ids.STAKEHOLDER_MINER: stakeholder_miner_node,
    node_ids.PERSONA_GENERATOR: persona_generator_node,
    node_ids.CHECKPOINT_PLAN: checkpoint_plan,
    node_ids.ASK_PERSONAS: ask_personas,
    node_ids.CHECKPOINT_PERSONAS: checkpoint_personas,
    node_ids.INTERVIEWER: interviewer_node,
    node_ids.PERSONA_AGENT: persona_agent_node,
    node_ids.ANALYST: analyst_node,
    node_ids.REWORK_ELICITATION: rework_elicitation_node,
    node_ids.ASK_ANALYSIS: ask_analysis,
    node_ids.CHECKPOINT_ANALYSIS: checkpoint_analysis,
    node_ids.REQUIREMENT_ENGINEER: requirement_engineer_node,
    node_ids.ASK_SPEC: ask_spec,
    node_ids.CHECKPOINT_SPEC: checkpoint_spec,
    node_ids.BACKLOG_MANAGER: backlog_manager_node,
    node_ids.VALIDATOR: validator_node,
    node_ids.INTENT_ROUTER: intent_router_node,
    node_ids.ASK_MESSAGE: ask_message,
}


def requirements_blueprint(definition: WorkflowDefinition) -> GraphBlueprint:
    """The nodes and the edges of the requirements workflow, from one version of its definition."""
    graph = definition.graph
    nodes = (
        *(
            BlueprintNode(node_id, _on_trail(node_id, function))
            for node_id, function in NODE_FUNCTIONS.items()
        ),
        BlueprintNode(node_ids.SAFE_POINT, safe_point_node, is_step=False),
    )
    targets_of: dict[NodeId, list[NodeId]] = {}
    for edge in graph.edges():
        targets = targets_of.setdefault(edge["source"], [])
        if edge["target"] not in targets:
            targets.append(edge["target"])
    # Every node goes to the safe point, which goes on along the edges of the node it follows.
    plain_edges = tuple(
        PlainEdge(source, node_ids.SAFE_POINT) for source in targets_of if source != node_ids.START
    )
    after_nodes = {target for targets in targets_of.values() for target in targets}
    routed_edges = (
        RoutedEdge(
            node_ids.START,
            partial(next_node_in, graph, node_ids.START),
            tuple(targets_of.get(node_ids.START, ())),
        ),
        RoutedEdge(
            node_ids.SAFE_POINT,
            partial(after_safe_point, graph),
            (*sorted(after_nodes | {node_ids.INTENT_ROUTER}), node_ids.END),
        ),
    )
    return GraphBlueprint(nodes, plain_edges, routed_edges)


def safe_point_node(_state: REState, context: RunContext) -> REStateUpdate:
    """The point between two nodes: the ids of the messages that the user sent meanwhile."""
    waiting = context.waiting_message_ids
    return {"waiting_messages": [] if waiting is None else waiting()}


def after_safe_point(graph: DefinitionGraph, state: REState) -> NodeId:
    """The node after the safe point: the intent router while messages wait, else the node after
    the one that ran last. A run that reaches its end leaves the messages to the run that they
    start, and an intent router that runs next reads them anyway."""
    trail = state.get("trail", [])
    following = next_node_in(graph, trail[-1] if trail else node_ids.START, state)
    if state.get("waiting_messages") and following not in {node_ids.END, node_ids.INTENT_ROUTER}:
        return node_ids.INTENT_ROUTER
    return following


def _on_trail(node_id: NodeId, function: NodeFunction) -> NodeFunction:
    """The function of a node, which also adds the node to the trail of the run, from which the
    limits of the edges count how many times a loop went round."""

    def run(state: REState, context: RunContext) -> REStateUpdate:
        update = function(state, context)
        return {**update, "trail": [node_id]}

    return run
