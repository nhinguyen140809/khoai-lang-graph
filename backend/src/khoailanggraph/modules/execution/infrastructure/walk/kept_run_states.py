"""The states that the walks of the runs kept, read for the runs by the id of each state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs import KeptRunStates

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.execution.application.walk.checkpoints import WalkGraphs
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class CheckpointKeptRunStates(KeptRunStates):
    """Reads a state in the thread of a run, from the store of the graph that the run walks."""

    def __init__(self, graphs: WalkGraphs) -> None:
        self._graphs = graphs

    def kept_state(
        self, workflow_name: str, workflow_version: int, run_id: RunId, checkpoint_id: str
    ) -> Mapping[str, object] | None:
        """See the port."""
        kept = self._graphs.checkpoints_of(workflow_name, workflow_version).get(
            run_id, checkpoint_id
        )
        return None if kept is None else kept.state
