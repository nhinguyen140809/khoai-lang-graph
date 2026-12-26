"""The node that a run goes to after a node: the first edge that leaves it whose option, condition
and limit allow it, in the order of the definition."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.domain.run_config import RunParameters
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    definition_of_run,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.conditions import CONDITIONS
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        EdgeDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
        DefinitionGraph,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import REState

# The kinds of limit that the engine counts: the runs of the source node of an edge, and the times
# the edge was taken. The other kinds leave the end of the loop to a node or to the user.
_RUNS_LIMIT = "runs"
_USES_LIMIT = "uses"
# The statuses of a run that leave the graph at once: a failed node, and a checkpoint that waits
# for the user. The executor decides what happens next.
_LEAVING_STATUSES = frozenset({RunStatus.FAILED, RunStatus.INTERRUPTED})


def next_node_in(graph: DefinitionGraph, node: NodeId, state: REState) -> NodeId:
    """The node after `node`, for the state of the run. A walk that continues a run names where it
    begins in `start_at`; a failed or waiting run leaves the graph at its end."""
    if node == node_ids.START:
        if state.get("start_at"):
            return NodeId(state["start_at"])
    elif state.get("status") in _LEAVING_STATUSES:
        return node_ids.END
    chosen = _chosen_option(graph, node, state)
    for edge in graph.edges():
        if edge["source"] != node:
            continue
        if edge["option"] not in {None, chosen}:
            continue
        condition = edge.get("condition")
        if condition is not None and not CONDITIONS[condition](state, edge, graph):
            continue
        if _limit_reached(edge, state):
            continue
        return edge["target"]
    msg = f"no edge of {node} is open for this state"
    raise LookupError(msg)


def next_node(node: NodeId, state: REState, workflow_version: int) -> NodeId:
    """The node after `node` in the definition of `workflow_version`, for the state of the run."""
    return next_node_in(definition_of_run(workflow_version).graph, node, state)


def _chosen_option(graph: DefinitionGraph, node: NodeId, state: REState) -> str | None:
    """The option that the user chose at a checkpoint, or its default option when the checkpoint
    holds no answer; None for a node that is not a review."""
    options = graph.checkpoint_options(node)
    if not options:
        return None
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == node:
            return str(outcome["option"])
    return next((option["key"] for option in options if option["is_default"]), None)


def _limit_reached(edge: EdgeDefinition, state: REState) -> bool:
    """The loop that the edge closes ran as many times in this run as its limit allows."""
    limit = edge.get("limit")
    if limit is None or limit["parameter"] is None:
        return False
    trail = state.get("trail", [])
    if limit["kind"] == _RUNS_LIMIT:
        taken = trail.count(edge["source"])
    elif limit["kind"] == _USES_LIMIT:
        taken = sum(1 for pair in pairwise(trail) if pair == (edge["source"], edge["target"]))
    else:
        return False
    parameters = RunParameters.model_validate(state["run_config"].get("parameters", {}))
    allowed: int = getattr(parameters, limit["parameter"])
    return taken >= allowed
