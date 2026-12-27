"""The walk of the graph of a workflow with LangGraph: the only place that streams a graph, hands
its nodes what they need and names the states that it kept. It tells the run when a node is about
to run, the state after it and when a step asked the user; the run decides whether the walk goes
on.

The graph keeps the state of the run after each node in the thread of the run, so a walk begins a
new thread with a whole state, goes on in the thread with the decision of the user, or goes on as
the thread stopped."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, cast

from langgraph.types import Command

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.checkpoints import Checkpoint
from khoailanggraph.modules.execution.application.walk.workflow_walker import (
    NodeStarting,
    StateKept,
    UserAsked,
    WalkEvent,
    WorkflowWalker,
)
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from collections.abc import Iterator

    from khoailanggraph.modules.workflow import REState, RunContext
    from khoailanggraph.shared.kernel.aggregate_ids import RunId

# The graph counts its own supersteps, which may be more than the steps that the run counts; the
# limit of the graph leaves room for them, so that the run reaches its own limit first.
SUPERSTEPS_PER_STEP = 2
MIN_RECURSION_LIMIT = 50
# The graph keeps the state after a step before the next step begins.
SYNC_DURABILITY = "sync"
# What a node returned: the keys of the state that it changes.
type NodeReturn = workflow.REStateUpdate
# The config of a graph names the thread of a run, and a state kept in it, under these keys.
GRAPH_CONFIG = "configurable"
THREAD_ID = "thread_id"
CHECKPOINT_ID = "checkpoint_id"
# The key under which a state that the graph streams holds what a node asked the user.
ASKED_USER_KEY = "__interrupt__"


class StreamMode(StrEnum):
    """What the graph streams after each superstep: the tasks it starts and the whole state."""

    TASKS = "tasks"
    VALUES = "values"


class KeptState(Protocol):
    """A state that the graph kept in a thread: its values, the nodes that run next from it, the
    config that names it and when it was kept."""

    @property
    def values(self) -> Mapping[str, object]:
        """The workflow state."""
        ...

    @property
    def next(self) -> tuple[str, ...]:
        """The nodes that run next from this state."""
        ...

    @property
    def config(self) -> Mapping[str, object]:
        """The config that names the thread and this state in it."""
        ...

    @property
    def created_at(self) -> str | None:
        """When the state was kept, in ISO 8601; None for a thread that kept none."""
        ...


class StreamingGraph(Protocol):
    """The part of a compiled graph that the walk uses: a stream of what each superstep did, and
    the states that it kept in a thread."""

    def get_state(self, config: Mapping[str, object]) -> KeptState:
        """The latest state of the thread that `config` names; one without values when the thread
        kept none."""
        ...

    def get_state_history(self, config: Mapping[str, object]) -> Iterator[KeptState]:
        """Every state of the thread that `config` names, newest first."""
        ...

    def update_state(
        self, config: Mapping[str, object], values: Mapping[str, object], as_node: str
    ) -> Mapping[str, object]:
        """Keep `values` in the thread that `config` names as if the node `as_node` wrote them;
        the config that names the state kept."""
        ...

    def stream(
        self,
        graph_input: object,
        config: Mapping[str, object],
        *,
        stream_mode: list[StreamMode],
        context: RunContext,
        durability: str,
    ) -> Iterator[tuple[str, object]]:
        """Run the graph from `graph_input`, yielding the kind of each part and the part."""
        ...


class GraphWalker(WorkflowWalker):
    """Walks a compiled graph in the thread of each run to its end, or until the run stops
    reading."""

    def __init__(self, graph: object, max_steps: int) -> None:
        self._graph = streaming(graph)
        self._recursion_limit = max(max_steps * SUPERSTEPS_PER_STEP, MIN_RECURSION_LIMIT)

    def start(self, run_id: RunId, initial: REState, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        return self._walk(initial, run_id, context)

    def resume(self, run_id: RunId, decision_id: str, context: RunContext) -> Iterator[WalkEvent]:
        """See the port: the node that asked runs again and gets the decision."""
        return self._walk(Command(resume=decision_id), run_id, context)

    def continue_after_stop(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        return self._walk(None, run_id, context)

    def _walk(self, graph_input: object, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        for mode, payload in self._graph.stream(
            graph_input,
            {"recursion_limit": self._recursion_limit, **thread_config(str(run_id))},
            stream_mode=list(StreamMode),
            context=context,
            durability=SYNC_DURABILITY,
        ):
            if mode == StreamMode.TASKS:
                task = cast("dict[str, object]", payload)
                if _starts_node(task):
                    yield NodeStarting(NodeId(str(task["name"])))
            elif isinstance(payload, Mapping) and ASKED_USER_KEY in payload:
                yield UserAsked()
                return
            else:
                yield StateKept(cast("REState", payload))


def _starts_node(task: Mapping[str, object]) -> bool:
    """Whether the streamed task is a node about to run: a task that begins has an input."""
    return "input" in task  # noqa: PLR2004 - older than the rule


def streaming(graph: object) -> StreamingGraph:
    """The compiled graph as the walk uses it."""
    # The graph library types its stream for every mode at once; the walk asks for two.
    return cast("StreamingGraph", graph)


def thread_config(thread_id: str, checkpoint_id: str | None = None) -> dict[str, object]:
    """The config that names the thread, and the state kept in it when given."""
    named = {THREAD_ID: thread_id}
    if checkpoint_id is not None:
        named[CHECKPOINT_ID] = checkpoint_id
    return {GRAPH_CONFIG: named}


def kept_checkpoint_id(kept: KeptState) -> str | None:
    """The id of the kept state; None for the state of a thread that kept none."""
    named = kept.config.get(GRAPH_CONFIG)
    checkpoint_id = named.get(CHECKPOINT_ID) if isinstance(named, Mapping) else None
    return None if checkpoint_id is None else str(checkpoint_id)


def checkpoint_of(kept: KeptState) -> Checkpoint:
    """The kept state, as the walk reads it."""
    if kept.created_at is None:
        msg = "a thread that kept no state has no checkpoint"
        raise ValueError(msg)
    return Checkpoint(
        checkpoint_id=str(kept_checkpoint_id(kept)),
        state=dict(kept.values),
        next_nodes=tuple(NodeId(node) for node in kept.next),
        kept_at=datetime.fromisoformat(kept.created_at),
    )
