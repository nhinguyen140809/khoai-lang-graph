"""The graph of a workflow as LangGraph runs it: the nodes and the edges of the blueprint that the
workflow gives, put in a `StateGraph` and compiled, with the saver that keeps the state of each run
in the thread of the run. With the saver and the store of the states, this is one of the places
that import LangGraph."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from langgraph.graph import END, START, StateGraph

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.step_boundary import StepBoundary
from khoailanggraph.modules.workflow import REState, RunContext
from khoailanggraph.shared.kernel.step_wait import StepWaitsForUser

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langgraph.checkpoint.base import BaseCheckpointSaver
    from langgraph.graph.state import CompiledStateGraph
    from langgraph.runtime import Runtime

    from khoailanggraph.modules.workflow import GraphBlueprint, NodeFunction, REStateUpdate

# The compiled graph of a workflow, as the walk of a run drives it.
type CompiledGraph = CompiledStateGraph[REState, RunContext]


class _GraphNode(Protocol):
    """A node as the graph calls it, with the runtime of the run."""

    def __call__(self, state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        """The update of the state that the node returns."""
        ...


def _given_context(node: NodeFunction) -> _GraphNode:
    """The node as the graph calls it: the context of the run comes from the runtime, so that no
    node needs to know LangGraph. Each step counts in `step_seq` of the state. A step that already
    succeeded from this state gives back what it returned then, and its node does not run again;
    a step that runs is saved before the graph keeps the state after it, and a step that asked the
    user stops the graph until the user answered."""

    def run(state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        context = runtime.context
        step_seq = state.get("step_seq", 0) + 1
        boundary = context.elements.get(StepBoundary)
        if not isinstance(boundary, StepBoundary):
            return {**node(state, context), "step_seq": step_seq}
        saved = boundary.saved_update()
        if saved is not None:
            return {**saved, "step_seq": step_seq}
        try:
            update: REStateUpdate = {**node(state, context), "step_seq": step_seq}
        except StepWaitsForUser as waits:
            # The step asked the user: the graph stops on its own signal, and runs the node again
            # once the user answered.
            raise waits.signal from None
        boundary.record(state, update)
        return update

    return run


def _with_context(node: NodeFunction) -> _GraphNode:
    """A node that is no step of the run, as the graph calls it with the context of the run."""

    def run(state: REState, *, runtime: Runtime[RunContext]) -> Mapping[str, object]:
        return node(state, runtime.context)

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
        builder.add_node(
            node.id,
            _given_context(node.function) if node.is_step else _with_context(node.function),
        )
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
