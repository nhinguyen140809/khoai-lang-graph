"""The states of a run that its walk keeps between two steps, and the port that reads them. A walk
goes on from the latest one after its process stopped or after the user answered a review, and a
retry begins from a copy of the one before a step of another run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from khoailanggraph.modules.execution.application.walk.workflow_walker import WorkflowWalker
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
    # When the walk kept the state.
    kept_at: datetime


class WalkGraphs(Protocol):
    """The graphs that the walks of the process run, and the states that their walks keep."""

    def wait_for_user(self, asked: str) -> str:
        """Stop the node that runs now until the user answers what `asked` names, by raising
        `StepWaitsForUser`; when the walk goes on with the answer, give it back."""
        ...

    def walker_of(self, workflow_name: str, version: int, max_steps: int) -> WorkflowWalker:
        """The walker of the graph that a run of the workflow and version walks, for a run of at
        most `max_steps` steps."""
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


# The field of the state that counts the steps of a run.
STEP_SEQ = "step_seq"


def after_step_in(history: Sequence[Checkpoint], step_seq: int) -> Checkpoint | None:
    """In `history`, newest first, the state that the step with this key ended with: the oldest
    state of the next key."""
    found = [kept for kept in history if kept.state.get(STEP_SEQ) == step_seq + 1]
    return found[-1] if found else None


def before_step_in(history: Sequence[Checkpoint], step_seq: int, node: NodeId) -> Checkpoint | None:
    """In `history`, newest first, the latest state that the step with this key began from at
    `node`."""
    return next(
        (
            kept
            for kept in history
            if kept.state.get(STEP_SEQ) == step_seq and node in kept.next_nodes
        ),
        None,
    )
