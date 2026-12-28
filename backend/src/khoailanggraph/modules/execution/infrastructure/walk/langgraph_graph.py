"""The graph of a workflow as LangGraph runs it: the nodes and the edges of the blueprint that the
workflow gives, put in a `StateGraph` and compiled. This is the one place that imports LangGraph."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from langgraph.graph import END, START, StateGraph

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.step_replay import StepReplay
from khoailanggraph.modules.workflow import REState, RunContext

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langgraph.checkpoint.base import BaseCheckpointSaver
    from langgraph.graph.state import CompiledStateGraph
    from langgraph.runtime import Runtime

    from khoailanggraph.modules.workflow import GraphBlueprint, NodeFunction

# The compiled graph of a workflow, as the walk of a run drives it.
type CompiledGraph = CompiledStateGraph[REState, RunContext]


class _GraphNode(Protocol):
    """A node as the graph calls it, with the runtime of the run."""

    def __call__(self, state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        """The update of the state that the node returns."""
        ...


def _given_context(node: NodeFunction) -> _GraphNode:
    """The node as the graph calls it: the context of the run comes from the runtime, so that no
    node needs to know LangGraph. Each step counts in `step_seq` of the state; a step that already
    succeeded from this state gives back what it returned then, and its node does not run again."""

    def run(state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        context = runtime.context
        replay = context.elements.get(StepReplay)
        saved = replay.saved_update() if isinstance(replay, StepReplay) else None
        update = node(state, context) if saved is None else saved
        return {**update, "step_seq": state.get("step_seq", 0) + 1}

    return run


def _end_marked(node_id: str) -> str:
    """The id of a node, with the two ends of the blueprint turned into those of LangGraph."""
    if node_id == workflow.node_ids.END:
        return END
    if node_id == workflow.node_ids.START:
        return START
    return node_id


def compile_blueprint(
    blueprint: GraphBlueprint, checkpointer: BaseCheckpointSaver[str] | None = None
) -> CompiledGraph:
    """Assemble and compile the graph of a blueprint, with an optional checkpointer."""
    builder = StateGraph(REState, context_schema=RunContext)
    for node in blueprint.nodes:
        builder.add_node(node.id, _given_context(node.function))
    for edge in blueprint.plain_edges:
        builder.add_edge(_end_marked(edge.source), _end_marked(edge.target))
    for routed in blueprint.routed_edges:
        builder.add_conditional_edges(
            _end_marked(routed.source),
            routed.route,
            [_end_marked(target) for target in routed.targets],
        )
    return builder.compile(checkpointer=checkpointer)


def graph_of(workflow_name: str, version: int) -> CompiledGraph:
    """The graph that a run of the workflow and version walks. Raises `ValueError` for a workflow
    whose runs walk no graph and for a version that was never published."""
    return compile_blueprint(workflow.blueprint_of(workflow_name, version))
