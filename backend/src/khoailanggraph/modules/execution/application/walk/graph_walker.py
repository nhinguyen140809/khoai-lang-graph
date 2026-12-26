"""The walk of the graph of a workflow: the only place that streams a graph and hands its nodes what
they need. It tells the run when a node is about to run, what the node returned, and the state
after it; the run decides whether the walk goes on."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, cast

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.step_guards import Verdict

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from khoailanggraph.modules.workflow import REState, RunContext

# The graph counts its own supersteps, which may be more than the steps that the run counts; the
# limit of the graph leaves room for them, so that the run reaches its own limit first.
SUPERSTEPS_PER_STEP = 2
MIN_RECURSION_LIMIT = 50
# What a node returned: the keys of the state that it changes.
type NodeReturn = workflow.REStateUpdate
# What the graph streams that belongs to no node.
NOT_NODES = frozenset({"__interrupt__", "__end__"})


class StreamMode(StrEnum):
    """What the graph streams after each superstep: the tasks it starts, what each node returned,
    and the whole state."""

    TASKS = "tasks"
    UPDATES = "updates"
    VALUES = "values"


class StreamingGraph(Protocol):
    """The part of a compiled graph that the walk uses: a stream of what each superstep did."""

    def stream(
        self,
        state: REState,
        *,
        stream_mode: list[StreamMode],
        config: dict[str, int],
        context: RunContext,
    ) -> Iterator[tuple[str, object]]:
        """Run the graph from `state`, yielding the kind of each part and the part."""
        ...


class GraphWalker:
    """Walks a compiled graph from a state to its end, or until the run stops it."""

    def __init__(self, graph: object, max_steps: int) -> None:
        # The graph library types its stream for every mode at once; the walk asks for three.
        self._graph = cast("StreamingGraph", graph)
        self._recursion_limit = max(max_steps * SUPERSTEPS_PER_STEP, MIN_RECURSION_LIMIT)

    def walk(
        self,
        state: REState,
        context: RunContext,
        *,
        node_starting: Callable[[str], Verdict],
        node_returned: Callable[[NodeReturn], None],
        state_reached: Callable[[REState], bool],
    ) -> Verdict:
        """Walk from `state`. `node_starting` may stop the walk or redirect it to the intent router,
        and `state_reached` stops it by returning True. Returns `REDIRECT` when the walk must begin
        again at the intent router, else `STOP`."""
        for mode, payload in self._graph.stream(
            state,
            stream_mode=list(StreamMode),
            config={"recursion_limit": self._recursion_limit},
            context=context,
        ):
            if mode == StreamMode.TASKS:
                task = cast("dict[str, object]", payload)
                if "input" in task:  # noqa: PLR2004 - older than the rule
                    verdict = node_starting(str(task["name"]))
                    if verdict is not Verdict.PROCEED:
                        return verdict
            elif mode == StreamMode.UPDATES:
                for node, returned in cast("dict[str, NodeReturn | None]", payload).items():
                    if node not in NOT_NODES:
                        node_returned(returned or {})
            elif state_reached(cast("REState", payload)):
                return Verdict.STOP
        return Verdict.STOP
