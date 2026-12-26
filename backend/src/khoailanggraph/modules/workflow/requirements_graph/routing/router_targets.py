"""The steps that a message may be sent to."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)

if TYPE_CHECKING:
    from khoailanggraph.shared.kernel.node_id import NodeId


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
