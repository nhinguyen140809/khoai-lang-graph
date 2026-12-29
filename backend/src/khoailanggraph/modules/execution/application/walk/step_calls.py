"""The calls that the step which runs now made, kept for a rerun of the step after its process
stopped: the answers of the model and the results of the reads that may change meanwhile. A walk
that ends, whatever its outcome, forgets those of its run, so that a retry calls again."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.agents.middleware.replay import CallStore

if TYPE_CHECKING:
    from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class CallResults(Protocol):
    """The results of the calls that the steps of runs kept, as text, in the store of the
    process. A step is told apart by its run and its key."""

    def kept(self, run_id: RunId, step_seq: int, call_key: str) -> str | None:
        """The result that the step kept under the key, or None."""
        ...

    def keep(self, run_id: RunId, step_seq: int, call_key: str, result: str) -> None:
        """Keep the result of a call of the step under its key."""
        ...

    def forget(self, run_id: RunId) -> None:
        """Forget the results that every step of the run kept."""
        ...


@dataclass(frozen=True)
class StepCallStore(CallStore):
    """The store of calls of the step that runs now in a walk; with no step, or a step without a
    key, it keeps nothing."""

    results: CallResults
    steps: StepExecution

    def kept_result(self, call_key: str) -> str | None:
        """See the port."""
        step = self.steps.step
        if step is None or step.step_seq is None:
            return None
        return self.results.kept(step.run_id, step.step_seq, call_key)

    def keep_result(self, call_key: str, result: str) -> None:
        """See the port."""
        step = self.steps.step
        if step is not None and step.step_seq is not None:
            self.results.keep(step.run_id, step.step_seq, call_key, result)
