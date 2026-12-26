"""What happens to a run whose process stopped while it walked: it ends, or goes on from the step
that was lost."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.execution.application.ports import RunRewind
    from khoailanggraph.modules.runs import Run, RunEventLog, RunStep, RunStepStore, RunStore
    from khoailanggraph.modules.threads import ThreadMessageStore
    from khoailanggraph.modules.usage import SyncCostLedger
    from khoailanggraph.shared.types.aggregate_ids import RunId
    from khoailanggraph.shared.types.clock import Clock


@dataclass(frozen=True)
class StoppedRunDependencies:
    """The stores that end a stopped run or undo its lost step, in one transaction, and the clock
    that dates what they write."""

    runs: RunStore
    steps: RunStepStore
    events: RunEventLog
    thread_messages: ThreadMessageStore
    costs: SyncCostLedger
    rewind: RunRewind
    clock: Clock


def runs_to_start_again(dependencies: StoppedRunDependencies) -> list[RunId]:
    """What the app does when it starts again: a run that was `running` lost the step in progress
    and fails with `server_restarted`; a run that was `queued` is returned to be started; a run
    that was `interrupted` waits as before."""
    queued: list[RunId] = []
    for run in dependencies.runs.walked_runs():
        if run.status == RunStatus.QUEUED:
            queued.append(run.id)
            continue
        fail_stopped_run(dependencies, run, messages.SERVER_RESTARTED)
    return queued


def fail_stopped_run(dependencies: StoppedRunDependencies, run: Run, message: str) -> None:
    """End a run whose process stopped, and undo the step that was lost."""
    dependencies.thread_messages.writes.lock_thread(run.thread_id)
    run.fail(dependencies.clock(), ErrorCode.SERVER_RESTARTED, message)
    for step in dependencies.steps.running_steps_of_run(run.id):
        _undo(dependencies, run, step, message)
    dependencies.events.append(
        run.id,
        RunEventType.ERROR,
        {"message": message, "code": ErrorCode.SERVER_RESTARTED, "stage": run.current_stage},
    )
    done = dependencies.events.append(run.id, RunEventType.DONE, {"status": RunStatus.FAILED})
    run.note_last_event(done, dependencies.clock())
    dependencies.runs.save(run)


def undo_lost_step(
    dependencies: StoppedRunDependencies, run: Run, review_step_id: UUID | None
) -> RunStep | None:
    """Undo the last step that a stopped process began in this part of the run, so that the walk
    can begin it again, and return it; None when no step began yet.

    A part starts with the run, or with the answer to the review that the step `review_step_id`
    asked. The last step is done again even if it had ended, because what comes after it was not
    recorded; this happens when the process stops between two steps.
    """
    steps = dependencies.steps
    review_step = None if review_step_id is None else steps.by_id(review_step_id)
    lost_step = steps.last_step_after(
        run.id, review_step.sequence if review_step is not None else 0
    )
    if lost_step is None:
        return None
    _undo(dependencies, run, lost_step, messages.STEP_LOST)
    # The state after it counts no more; a step begins with the state of the last step that has one.
    steps.keep_state(lost_step.id, None)
    dependencies.thread_messages.deliveries.take_back_from_step(lost_step.id)
    usage = dependencies.costs.usage_of_sources([lost_step.id]).get(lost_step.id, UsageTotals())
    dependencies.events.append(
        run.id,
        RunEventType.NODE_END,
        {
            "node": lost_step.node,
            "step_id": str(lost_step.id),
            "status": lost_step.status,
            "usage": asdict(usage),
        },
        step_id=lost_step.id,
    )
    return lost_step


def _undo(dependencies: StoppedRunDependencies, run: Run, step: RunStep, reason: str) -> None:
    """Close a lost step, and put the project back to how it was before it. A step saves its writes
    only when it succeeds; this takes away what a step left in another way."""
    step.undo(dependencies.clock(), reason)
    dependencies.steps.save(step)
    dependencies.rewind.bring_back_before(step, run.project_id)
