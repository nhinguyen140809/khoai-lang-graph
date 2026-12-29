"""The walk of the graph of a workflow, as the run sees it: where one walk begins, what each walk
tells the run as it goes, and the port that walks the graph. The run decides after each event
whether the walk goes on; it stops the walk by no longer reading its events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterator

    from khoailanggraph.modules.runs import RunStep
    from khoailanggraph.modules.workflow import REState, RunContext
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class WalkStart:
    """Where one walk of a run begins."""

    # The state that the walk begins with, as the guards and the first step read it.
    state: REState
    # The walk begins the thread of the run with the whole of `state`: what the thread kept
    # before is forgotten. Otherwise the walk goes on in the thread as it stopped.
    begins_thread: bool = False
    # The id of the decision of the user that the step which waited for it goes on with.
    decision_id: str | None = None
    # The step that waited for the user, which its node goes on as.
    resumed_step: RunStep | None = None

    @classmethod
    def of_new_thread(cls, state: REState) -> WalkStart:
        """A walk that begins the thread of the run with the whole of `state`."""
        return cls(state=state, begins_thread=True)


@dataclass(frozen=True)
class NodeStarting:
    """A node of the graph is about to run."""

    node: NodeId


@dataclass(frozen=True)
class StateKept:
    """The graph kept the state after a node."""

    state: REState


@dataclass(frozen=True)
class UserAsked:
    """A step asked the user: the walk stops until the user answers."""


# What a walk tells the run, in the order it happens.
type WalkEvent = NodeStarting | StateKept | UserAsked


class WorkflowWalker(Protocol):
    """Walks the graph of the runs of one workflow and version, in the thread of each run."""

    def start(self, run_id: RunId, initial: REState, context: RunContext) -> Iterator[WalkEvent]:
        """Begin the thread of the run with `initial` and walk it."""
        ...

    def resume(self, run_id: RunId, decision_id: str, context: RunContext) -> Iterator[WalkEvent]:
        """Walk on in the thread of the run with the decision that the step waiting for the
        user gets."""
        ...

    def continue_after_stop(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        """Walk on in the thread of the run from the state it kept last."""
        ...
