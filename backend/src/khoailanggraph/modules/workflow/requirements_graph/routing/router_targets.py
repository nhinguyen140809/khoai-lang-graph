"""The steps that a message may be sent to."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class RouterTarget:
    """A step that the intent router may send a message to, and the case in which it does, as the
    edge to the step gives it; empty for an edge that gives none."""

    node: NodeId
    when: str


def router_targets(definition: WorkflowDefinition) -> list[RouterTarget]:
    """The steps that the intent router may send a message to: the agents that its edges lead to
    in `definition`, in the order of the stages of the work."""
    graph = definition.graph
    agents = graph.agent_nodes()
    nodes = graph.nodes()
    stages = list(graph.stages())
    targets = [
        RouterTarget(edge["target"], edge.get("when", ""))
        for edge in graph.edges()
        if edge["source"] == node_ids.INTENT_ROUTER and edge["target"] in agents
    ]

    def stage_position(target: RouterTarget) -> int:
        stage = nodes[target.node].get("stage")
        return stages.index(stage) if stage in stages else len(stages)

    return sorted(targets, key=stage_position)


def target_lines(targets: list[RouterTarget]) -> str:
    """One line for each target, from the first step of the work to the last, with the case in
    which the router chooses it."""
    return "\n".join(
        f"- `{target.node}`: {target.when}" if target.when else f"- `{target.node}`"
        for target in targets
    )
