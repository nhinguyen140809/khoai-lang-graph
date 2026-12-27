"""The states of a run that its walk keeps between two steps, and the port that reads them. A walk
goes on from the latest one after its process stopped or after the user answered a review, and a
retry begins from a copy of the one before a step of another run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class Checkpoint:
    """One state of a run that its walk kept, between two steps or after the input of a walk."""

    checkpoint_id: str
    # The workflow state, with JSON values only.
    state: Mapping[str, object]
    # The nodes that the walk runs next from this state; none at the end of the graph and at a
    # review that waits for the user.
    next_nodes: tuple[NodeId, ...]


class WalkGraphs(Protocol):
    """The graphs that the walks of the process run, and the states that their walks keep."""

    def wait_for_user(self, asked: str) -> str:
        """Stop the node that runs now until the user answers what `asked` names, by raising
        `StepWaitsForUser`; when the walk goes on with the answer, give it back."""
        ...

    def answer_input(self, answer: str) -> object:
        """What a walk writes into the thread of a run to go on with `answer` to the question that
        stopped it."""
        ...

    def graph_of(self, workflow_name: str, version: int) -> object:
        """The graph that a run of the workflow and version walks."""
        ...

    def checkpoints_of(self, workflow_name: str, version: int) -> CheckpointStore:
        """The states that the walks of the runs of the workflow and version kept."""
        ...


class CheckpointStore(Protocol):
    """Reads the states that the walks of each run kept, in the thread of the run."""

    def latest(self, run_id: RunId) -> Checkpoint | None:
        """The state that the last walk of the run kept last; None when no walk kept one."""
        ...

    def get(self, run_id: RunId, checkpoint_id: str) -> Checkpoint | None:
        """The state with this id in the thread of the run; None when the thread does not keep
        it."""
        ...

    def history(self, run_id: RunId) -> Sequence[Checkpoint]:
        """Every state that the walks of the run kept, newest first."""
        ...

    def after_step(self, run_id: RunId, step_seq: int) -> Checkpoint | None:
        """The state that the step with this key ended with, before anything changed it."""
        ...

    def before_step(self, run_id: RunId, step_seq: int, node: NodeId) -> Checkpoint | None:
        """The state that the step with this key began from at `node`; the latest one when the
        walk began that step more than once."""
        ...

    def fork(self, source: Checkpoint, into: RunId, changes: Mapping[str, object]) -> Checkpoint:
        """Copy `source`, with `changes` over its fields, as the first state of the thread of the
        run `into`, so that its walk runs next what `source` ran next. Raises `ValueError` when
        no node of the graph leads there for that state."""
        ...

    def forget(self, run_id: RunId) -> None:
        """Forget every state kept for the run, so that its next walk begins a new thread."""
        ...
