"""The runs, read and changed in one synchronous transaction: take a run under the lock of its
thread, read it as it is stored now, keep its changes, start a run and remove one. Every method
reads and writes in the transaction of its caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.run import NewRun, Run
    from khoailanggraph.modules.workflow import StageName
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId
    from khoailanggraph.shared.types.run_status import RunStatus


class RunStore(Protocol):
    """The runs, read and changed in the transaction of a walk."""

    def locked(self, run_id: RunId) -> Run | None:
        """The run as it is now, under the lock of its thread: nothing else starts, ends or
        resumes it until the transaction ends. None when there is none."""
        ...

    def current(self, run_id: RunId) -> Run | None:
        """The run as it is stored now, with what other transactions committed meanwhile."""
        ...

    def status_now(self, run_id: RunId) -> RunStatus | None:
        """The status of the run as it is stored now, such as a cancel that a request committed."""
        ...

    def unfinished_of_thread(self, thread_id: ThreadId, workflow_name: str) -> Run | None:
        """The run of the workflow in the thread that is queued, running or waiting for a review;
        a thread has at most one for each workflow."""
        ...

    def walked_runs(self) -> list[Run]:
        """The runs that are queued or running: the ones that a walker takes or has taken."""
        ...

    def save(self, run: Run) -> None:
        """Keep what the walk changed of the run. A field that the walk did not change keeps what
        another transaction wrote, such as a cancel."""
        ...

    def start(self, new_run: NewRun) -> Run:
        """Keep a new queued run with the next number of its thread. Raises
        `UnfinishedRunExistsError` when the thread already has an unfinished run of the workflow,
        and `NotNumberedError` when no number could be taken."""
        ...

    def discard(self, run_id: RunId) -> None:
        """Remove a run that leaves nothing to show, with its steps and its log."""
        ...

    def retried_step_of(self, run: Run) -> UUID | None:
        """The step of another run that `run` retries from; None for a run that is not a retry."""
        ...

    def follow_up_of(self, run: Run, new_run_id: RunId, stage: StageName) -> NewRun:
        """The run that the messages left pending by `run` start: the same workflow, settings and
        choices of the sender, beginning at `stage`."""
        ...

    def spent_this_month_beside(self, run: Run) -> float:
        """What the user who started the run spent this month beside it, in US dollars."""
        ...
