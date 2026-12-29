"""A store of the states of a run over a graph of two nodes, kept by the graph library after one
walk of the run to its end."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver

from khoailanggraph.modules.execution.infrastructure.walk.langgraph_checkpoint_store import (
    LangGraphCheckpointStore,
)
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import compile_blueprint
from khoailanggraph.modules.workflow import (
    BlueprintNode,
    GraphBlueprint,
    PlainEdge,
    make_initial_state,
    node_ids,
)
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow import REState, REStateUpdate, RunContext

# The two nodes of the graph, in the order a walk runs them.
FIRST, SECOND = "first", "second"


def walked_store() -> tuple[LangGraphCheckpointStore, RunId]:
    store, run_id, _saver = walked_store_and_saver()
    return store, run_id


def walked_store_and_saver() -> tuple[LangGraphCheckpointStore, RunId, InMemorySaver]:
    """A store over a graph of two nodes whose run walked once to its end."""

    def node(_state: REState, _context: RunContext) -> REStateUpdate:
        return {}

    def counted(name: str) -> BlueprintNode:
        def run(state: REState, context: RunContext) -> REStateUpdate:
            return {**node(state, context), "step_seq": state.get("step_seq", 0) + 1}

        return BlueprintNode(name, run)

    saver = InMemorySaver()
    blueprint = GraphBlueprint(
        nodes=(counted(FIRST), counted(SECOND)),
        plain_edges=(
            PlainEdge(node_ids.START, FIRST),
            PlainEdge(FIRST, SECOND),
            PlainEdge(SECOND, node_ids.END),
        ),
        routed_edges=(),
    )
    graph = compile_blueprint(blueprint, saver)
    run_id = RunId(uuid4())
    state = make_initial_state("project-1", "An idea", {}, first_run=True)
    state["step_seq"] = 0
    graph.invoke(state, {"configurable": {"thread_id": str(run_id)}}, context=fake_run_context())
    return (
        LangGraphCheckpointStore(graph, saver.delete_thread, blueprint.source_into),
        run_id,
        saver,
    )
