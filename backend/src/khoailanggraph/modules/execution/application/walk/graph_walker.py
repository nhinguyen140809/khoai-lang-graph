"""The walk of the graph of a workflow: the only place that streams a graph, hands its nodes what
they need and reads the states it kept. It tells the run when a node is about to run and the state
after it; the run decides whether the walk goes on.

The graph keeps the state of the run after each step in the thread of the run, so a walk begins
either a new thread with a whole state, or goes on in the thread of the run: with the fields that
change, or as the thread stopped."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, cast

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.checkpoints import (
    Checkpoint,
    CheckpointStore,
)
from khoailanggraph.modules.execution.application.walk.step_guards import Verdict
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from khoailanggraph.modules.runs import RunStep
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
# The field of the state that counts the steps of a run.
STEP_SEQ = "step_seq"
# The key under which a state that the graph streams holds what a node asked the user.
ASKED_USER_KEY = "__interrupt__"


class StreamMode(StrEnum):
    """What the graph streams after each superstep: the tasks it starts and the whole state."""

    TASKS = "tasks"
    VALUES = "values"


@dataclass(frozen=True)
class WalkStart:
    """Where one walk of a run begins."""

    # The state that the walk begins with, as the guards and the first step read it.
    state: REState
    # What the walk writes into the thread of the run before the first node: a whole state for a
    # new thread, the fields that change for a thread that goes on, or None to go on as the
    # thread stopped.
    graph_input: Mapping[str, object] | None
    # The walk begins a new thread: what the thread of the run kept before is forgotten.
    new_thread: bool = False
    # The kept state that the walk goes on from, instead of the latest one of the thread.
    from_checkpoint: str | None = None
    # The id of the decision of the user that the step which waited for it goes on with.
    decision_id: str | None = None
    # The step that waited for the user, which its node goes on as.
    resumed_step: RunStep | None = None

    @classmethod
    def of_new_thread(cls, state: REState) -> WalkStart:
        """A walk that begins a new thread with the whole of `state`."""
        return cls(state=state, graph_input=state, new_thread=True)


class KeptState(Protocol):
    """A state that the graph kept in a thread: its values, the nodes that run next from it, and
    the config that names it."""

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


class GraphWalker:
    """Walks a compiled graph in the thread of a run to its end, or until the run stops it."""

    def __init__(self, graph: object, max_steps: int) -> None:
        self._graph = _streaming(graph)
        self._recursion_limit = max(max_steps * SUPERSTEPS_PER_STEP, MIN_RECURSION_LIMIT)

    def walk(  # noqa: PLR0913 - the input, the thread and the three hooks of the run
        self,
        graph_input: object,
        context: RunContext,
        *,
        thread_id: str,
        from_checkpoint: str | None,
        node_starting: Callable[[str], Verdict],
        state_reached: Callable[[REState], bool],
    ) -> Verdict:
        """Walk the thread `thread_id` from `graph_input`. `node_starting` may stop the walk or
        redirect it to the intent router, and `state_reached` stops it by returning True. Returns
        `REDIRECT` when the walk must begin again at the intent router, `WAIT` when a step asked
        the user, else `STOP`."""
        for mode, payload in self._graph.stream(
            graph_input,
            {
                "recursion_limit": self._recursion_limit,
                **_thread_config(thread_id, from_checkpoint),
            },
            stream_mode=list(StreamMode),
            context=context,
            durability=SYNC_DURABILITY,
        ):
            if mode == StreamMode.TASKS:
                task = cast("dict[str, object]", payload)
                if "input" in task:  # noqa: PLR2004 - older than the rule
                    verdict = node_starting(str(task["name"]))
                    if verdict is not Verdict.PROCEED:
                        return verdict
            elif isinstance(payload, Mapping) and ASKED_USER_KEY in payload:
                return Verdict.WAIT
            elif state_reached(cast("REState", payload)):
                return Verdict.STOP
        return Verdict.STOP


class ThreadCheckpointStore(CheckpointStore):
    """Reads the states that the walks of the runs of one graph kept: the thread of a run is
    named by its id."""

    def __init__(
        self,
        graph: object,
        forget_thread: Callable[[str], None],
        source_into: Callable[[str, REState], str | None],
    ) -> None:
        self._graph = _streaming(graph)
        self._forget_thread = forget_thread
        # A node whose edges lead to a node for a state, as the blueprint of the graph routes.
        self._source_into = source_into

    def latest(self, run_id: RunId) -> Checkpoint | None:
        """See the port."""
        kept = self._graph.get_state(_thread_config(str(run_id)))
        return None if _checkpoint_id_of(kept) is None else _checkpoint_of(kept)

    def get(self, run_id: RunId, checkpoint_id: str) -> Checkpoint | None:
        """See the port."""
        kept = self._graph.get_state(_thread_config(str(run_id), checkpoint_id))
        return None if _checkpoint_id_of(kept) is None else _checkpoint_of(kept)

    def history(self, run_id: RunId) -> list[Checkpoint]:
        """See the port."""
        return [
            _checkpoint_of(kept)
            for kept in self._graph.get_state_history(_thread_config(str(run_id)))
        ]

    def after_step(self, run_id: RunId, step_seq: int) -> Checkpoint | None:
        """See the port."""
        # The history comes newest first; the step ended with the oldest state of the next key.
        found = [kept for kept in self.history(run_id) if kept.state.get(STEP_SEQ) == step_seq + 1]
        return found[-1] if found else None

    def before_step(self, run_id: RunId, step_seq: int, node: NodeId) -> Checkpoint | None:
        """See the port."""
        return next(
            (
                kept
                for kept in self.history(run_id)
                if kept.state.get(STEP_SEQ) == step_seq and node in kept.next_nodes
            ),
            None,
        )

    def fork(self, source: Checkpoint, into: RunId, changes: Mapping[str, object]) -> Checkpoint:
        """See the port: the copy is kept as written by a node whose edges lead to the node that
        `source` ran next, so that the graph routes there again."""
        values = {**source.state, **changes}
        targets = source.next_nodes
        if len(targets) != 1:
            msg = f"a state that runs {list(targets)} next cannot be copied to begin a walk"
            raise ValueError(msg)
        as_node = self._source_into(targets[0], workflow.checked_state(values))
        if as_node is None:
            msg = f"no node of the graph leads to {targets[0]} for the copied state"
            raise ValueError(msg)
        self._graph.update_state(_thread_config(str(into)), values, as_node)
        forked = self.latest(into)
        if forked is None or forked.next_nodes != targets:
            msg = f"the copied state does not run {targets[0]} next"
            raise ValueError(msg)
        return forked

    def forget(self, run_id: RunId) -> None:
        """See the port."""
        self._forget_thread(str(run_id))


def _streaming(graph: object) -> StreamingGraph:
    """The compiled graph as the walk uses it."""
    # The graph library types its stream for every mode at once; the walk asks for two.
    return cast("StreamingGraph", graph)


def _thread_config(thread_id: str, checkpoint_id: str | None = None) -> dict[str, object]:
    """The config that names the thread, and the state kept in it when given."""
    named = {THREAD_ID: thread_id}
    if checkpoint_id is not None:
        named[CHECKPOINT_ID] = checkpoint_id
    return {GRAPH_CONFIG: named}


def _checkpoint_id_of(kept: KeptState) -> str | None:
    """The id of the kept state; None for the state of a thread that kept none."""
    named = kept.config.get(GRAPH_CONFIG)
    checkpoint_id = named.get(CHECKPOINT_ID) if isinstance(named, Mapping) else None
    return None if checkpoint_id is None else str(checkpoint_id)


def _checkpoint_of(kept: KeptState) -> Checkpoint:
    """The kept state, as the walk reads it."""
    return Checkpoint(
        checkpoint_id=str(_checkpoint_id_of(kept)),
        state=dict(kept.values),
        next_nodes=tuple(NodeId(node) for node in kept.next),
    )
