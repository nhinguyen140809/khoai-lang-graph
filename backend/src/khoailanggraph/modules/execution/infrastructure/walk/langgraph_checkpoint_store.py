"""The states that the walks of the runs of one graph kept, read and copied with LangGraph in the
thread of each run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.checkpoints import (
    Checkpoint,
    CheckpointStore,
    after_step_in,
    before_step_in,
)
from khoailanggraph.modules.execution.infrastructure.walk.graph_walker import (
    checkpoint_of,
    kept_checkpoint_id,
    streaming,
    thread_config,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from khoailanggraph.modules.workflow import REState
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.node_id import NodeId


class LangGraphCheckpointStore(CheckpointStore):
    """Reads the states that the walks of the runs of one graph kept: the thread of a run is
    named by its id."""

    def __init__(
        self,
        graph: object,
        forget_thread: Callable[[str], None],
        source_into: Callable[[str, REState], str | None],
    ) -> None:
        self._graph = streaming(graph)
        self._forget_thread = forget_thread
        # A node whose edges lead to a node for a state, as the blueprint of the graph routes.
        self._source_into = source_into

    def latest(self, run_id: RunId) -> Checkpoint | None:
        """See the port."""
        kept = self._graph.get_state(thread_config(str(run_id)))
        return None if kept_checkpoint_id(kept) is None else checkpoint_of(kept)

    def get(self, run_id: RunId, checkpoint_id: str) -> Checkpoint | None:
        """See the port."""
        kept = self._graph.get_state(thread_config(str(run_id), checkpoint_id))
        return None if kept_checkpoint_id(kept) is None else checkpoint_of(kept)

    def history(self, run_id: RunId) -> list[Checkpoint]:
        """See the port."""
        return [
            checkpoint_of(kept)
            for kept in self._graph.get_state_history(thread_config(str(run_id)))
        ]

    def after_step(self, run_id: RunId, step_seq: int) -> Checkpoint | None:
        """See the port."""
        return after_step_in(self.history(run_id), step_seq)

    def before_step(self, run_id: RunId, step_seq: int, node: NodeId) -> Checkpoint | None:
        """See the port."""
        return before_step_in(self.history(run_id), step_seq, node)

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
        self._graph.update_state(thread_config(str(into)), values, as_node)
        forked = self.latest(into)
        if forked is None or forked.next_nodes != targets:
            msg = f"the copied state does not run {targets[0]} next"
            raise ValueError(msg)
        return forked

    def forget(self, run_id: RunId) -> None:
        """See the port."""
        self._forget_thread(str(run_id))
