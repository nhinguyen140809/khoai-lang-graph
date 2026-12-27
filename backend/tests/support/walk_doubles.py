"""The walk of a run without a graph library: the states of each run in a list, and a walker that
tells the run the events of a script."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.walk.checkpoints import (
    Checkpoint,
    CheckpointStore,
    after_step_in,
    before_step_in,
)
from khoailanggraph.modules.execution.application.walk.workflow_walker import (
    WalkEvent,
    WorkflowWalker,
)
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from khoailanggraph.modules.workflow import REState, RunContext
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


# When the first state of a run is kept; each later one is kept a second after the one before.
FIRST_KEPT_AT = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class InMemoryCheckpointStore(CheckpointStore):
    """The states that the walks of each run kept, oldest first, with ids in the order kept."""

    threads: dict[RunId, list[Checkpoint]] = field(default_factory=dict)

    def keep(self, run_id: RunId, state: Mapping[str, object], *next_nodes: str) -> Checkpoint:
        """Keep `state` as the latest of the run, with the nodes that run next."""
        kept = self.threads.setdefault(run_id, [])
        checkpoint = Checkpoint(
            checkpoint_id=f"{run_id}-{len(kept)}",
            state=dict(state),
            next_nodes=tuple(NodeId(node) for node in next_nodes),
            kept_at=FIRST_KEPT_AT + timedelta(seconds=len(kept)),
        )
        kept.append(checkpoint)
        return checkpoint

    def latest(self, run_id: RunId) -> Checkpoint | None:
        """See the port."""
        kept = self.threads.get(run_id)
        return kept[-1] if kept else None

    def get(self, run_id: RunId, checkpoint_id: str) -> Checkpoint | None:
        """See the port."""
        return next(
            (kept for kept in self.history(run_id) if kept.checkpoint_id == checkpoint_id), None
        )

    def history(self, run_id: RunId) -> Sequence[Checkpoint]:
        """See the port."""
        return list(reversed(self.threads.get(run_id, [])))

    def after_step(self, run_id: RunId, step_seq: int) -> Checkpoint | None:
        """See the port."""
        return after_step_in(self.history(run_id), step_seq)

    def before_step(self, run_id: RunId, step_seq: int, node: NodeId) -> Checkpoint | None:
        """See the port."""
        return before_step_in(self.history(run_id), step_seq, node)

    def fork(self, source: Checkpoint, into: RunId, changes: Mapping[str, object]) -> Checkpoint:
        """See the port; any state that runs one node next may be copied."""
        if len(source.next_nodes) != 1:
            msg = f"a state that runs {list(source.next_nodes)} next cannot be copied"
            raise ValueError(msg)
        return self.keep(into, {**source.state, **changes}, *source.next_nodes)

    def forget(self, run_id: RunId) -> None:
        """See the port."""
        self.threads.pop(run_id, None)


@dataclass(frozen=True)
class WalkCall:
    """How the run asked the walker to walk: `start`, `resume` or `continue_after_stop`."""

    method: str
    run_id: RunId
    decision_id: str | None = None
    initial: REState | None = None


@dataclass
class FakeWorkflowWalker(WorkflowWalker):
    """Tells each walk the events of `script`, and keeps how the run asked."""

    script: Sequence[WalkEvent] = ()
    calls: list[WalkCall] = field(default_factory=list)
    # How many events the run read before it stopped the walk.
    events_read: int = 0

    def start(self, run_id: RunId, initial: REState, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("start", run_id, initial=initial))
        return self._events()

    def resume(self, run_id: RunId, decision_id: str, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("resume", run_id, decision_id=decision_id))
        return self._events()

    def continue_after_stop(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("continue_after_stop", run_id))
        return self._events()

    def _events(self) -> Iterator[WalkEvent]:
        for event in self.script:
            self.events_read += 1
            yield event
