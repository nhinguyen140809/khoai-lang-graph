"""What happens to a run whose process stopped while it walked: it ends, or goes on from the step
that was lost."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.ports import RunRewind
from khoailanggraph.modules.execution.infrastructure import restore
from khoailanggraph.modules.runs.adapters import run_event_log, run_step_store, run_store
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.origin import Actor, Origin
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs import Run, RunStep, RunStepStore, RunStore
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId, UserId

RESTARTED = "The server restarted while the run was working."
STEP_LOST = "The process that ran the step stopped; the step runs again."


def recover_runs(engine: Engine) -> list[RunId]:
    """What the API does when it starts again: a run that was `running` lost the step in
    progress and fails with `server_restarted`; a run that was `queued` is returned to be started;
    a run that was `interrupted` waits as before."""
    queued: list[RunId] = []
    with make_sync_session_factory(engine)() as session:
        runs = run_store(session)
        for run in runs.walked_runs():
            if run.status == RunStatus.QUEUED:
                queued.append(run.id)
                continue
            fail_stopped_run(session, runs, run, RESTARTED)
        session.commit()
    return queued


def fail_stopped_run(session: Session, runs: RunStore, run: Run, message: str) -> None:
    """End a run whose process stopped, and undo the step that was lost."""
    thread_message_store(session).writes.lock_thread(run.thread_id)
    run.fail(utcnow(), ErrorCode.SERVER_RESTARTED, message)
    steps = run_step_store(session)
    for step in steps.running_steps_of_run(run.id):
        _undo(session, steps, run, step, message)
    events = run_event_log(session)
    events.append(
        run.id,
        RunEventType.ERROR,
        {"message": message, "code": ErrorCode.SERVER_RESTARTED, "stage": run.current_stage},
    )
    done = events.append(run.id, RunEventType.DONE, {"status": RunStatus.FAILED})
    run.note_last_event(done, utcnow())
    runs.save(run)


def _undo(session: Session, steps: RunStepStore, run: Run, step: RunStep, reason: str) -> None:
    """Close a lost step, and put the project back to how it was before it. A step saves its writes
    only when it succeeds; this takes away what a step left in another way."""
    step.undo(utcnow(), reason)
    steps.save(step)
    restore.bring_back(
        session, run.project_id, step, Origin.of_agent(run_id=run.id, step_id=step.id)
    )


def undo_lost_step(
    session: Session, steps: RunStepStore, run: Run, review_step_id: UUID | None
) -> RunStep | None:
    """Undo the last step that a stopped process began in this part of the run, so that the walk
    can begin it again, and return it; None when no step began yet.

    A part starts with the run, or with the answer to the review that the step `review_step_id`
    asked. The last step is done again even if it had ended, because what comes after it was not
    recorded; this happens when the process stops between two steps.
    """
    review_step = None if review_step_id is None else steps.by_id(review_step_id)
    lost_step = steps.last_step_after(
        run.id, review_step.sequence if review_step is not None else 0
    )
    if lost_step is None:
        return None
    _undo(session, steps, run, lost_step, STEP_LOST)
    # The state after it counts no more; a step begins with the state of the last step that has one.
    steps.keep_state(lost_step.id, None)
    thread_message_store(session).deliveries.take_back_from_step(lost_step.id)
    run_event_log(session).append(
        run.id,
        RunEventType.NODE_END,
        {
            "node": lost_step.node,
            "step_id": str(lost_step.id),
            "status": lost_step.status,
            "usage": asdict(
                sync_cost_ledger(session)
                .usage_of_sources([lost_step.id])
                .get(lost_step.id, UsageTotals())
            ),
        },
        step_id=lost_step.id,
    )
    return lost_step


class SqlRunRewind(RunRewind):
    """The undo of the steps of a run, in the session of its walk."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def undo_lost_step(self, run: Run, review_step_id: UUID | None) -> RunStep | None:
        """Undo the last step that a stopped process began in this part of the run."""
        return undo_lost_step(self._session, run_step_store(self._session), run, review_step_id)

    def bring_back_before(self, step: RunStep, project_id: ProjectId, by_user: UserId) -> None:
        """Set the documents of the project back to how they were before `step` ran."""
        by = Origin(actor=Actor.USER, user_id=by_user, run_id=step.run_id)
        restore.bring_back(self._session, project_id, step, by)
