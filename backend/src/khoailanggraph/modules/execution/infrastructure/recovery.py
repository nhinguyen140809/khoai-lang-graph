"""What happens to a run whose process stopped while it walked: it ends, or goes on from the step
that was lost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.execution.infrastructure import restore
from khoailanggraph.modules.model_access import usage_of
from khoailanggraph.modules.runs.infrastructure.events import append_event
from khoailanggraph.modules.runs.infrastructure.tables import InterruptRow, RunRow, RunStepRow
from khoailanggraph.modules.threads.infrastructure.delivery import take_back_from_step
from khoailanggraph.modules.threads.infrastructure.sequence import lock_thread
from khoailanggraph.modules.workflow import StepStatus
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.origin import Origin
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import RunId

RESTARTED = "The server restarted while the run was working."
STEP_LOST = "The process that ran the step stopped; the step runs again."


def recover_runs(engine: Engine) -> list[RunId]:
    """What the API does when it starts again: a run that was `running` lost the step in
    progress and fails with `server_restarted`; a run that was `queued` is returned to be started;
    a run that was `interrupted` waits as before."""
    queued: list[RunId] = []
    unfinished = select(RunRow).where(RunRow.status.in_((RunStatus.QUEUED, RunStatus.RUNNING)))
    with make_sync_session_factory(engine)() as session:
        for run in session.scalars(unfinished).all():
            if run.status == RunStatus.QUEUED:
                queued.append(run.id)
                continue
            fail_stopped_run(session, run, RESTARTED)
        session.commit()
    return queued


def fail_stopped_run(session: Session, run: RunRow, message: str) -> None:
    """End a run whose process stopped, and undo the step that was lost."""
    session.execute(lock_thread(run.thread_id))
    run.status = RunStatus.FAILED
    run.error_code = ErrorCode.SERVER_RESTARTED
    run.error_message = message
    run.error_stage = run.current_stage
    run.finished_at = utcnow()
    for step in session.scalars(
        select(RunStepRow).where(
            RunStepRow.run_id == run.id, RunStepRow.status == StepStatus.RUNNING
        )
    ).all():
        _undo(session, run, step, message)
    append_event(
        session,
        run.id,
        RunEventType.ERROR,
        {"message": message, "code": run.error_code, "stage": run.error_stage},
    )
    run.last_event_id = append_event(
        session, run.id, RunEventType.DONE, {"status": RunStatus.FAILED}
    )


def _undo(session: Session, run: RunRow, step: RunStepRow, reason: str) -> None:
    """Close a lost step, and put the project back to how it was before it. A step saves its writes
    only when it succeeds; this takes away what a step left in another way."""
    step.status = StepStatus.FAILED
    step.error = reason
    step.finished_at = utcnow()
    restore.bring_back(
        session, run.project_id, step, Origin.of_agent(run_id=run.id, step_id=step.id)
    )


def undo_lost_step(
    session: Session, run: RunRow, answered: InterruptRow | None
) -> RunStepRow | None:
    """Undo the last step that a stopped process began in this part of the run, so that the walk
    can begin it again, and return it; None when no step began yet.

    A part starts with the run, or with the answer to a review. The last step is done again even if
    it had ended, because what comes after it was not recorded; this happens when the process stops
    between two steps.
    """
    review_step = session.get(RunStepRow, answered.step_id) if answered is not None else None
    lost_step = session.scalar(
        select(RunStepRow)
        .where(
            RunStepRow.run_id == run.id,
            RunStepRow.sequence > (review_step.sequence if review_step is not None else 0),
        )
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )
    if lost_step is None:
        return None
    _undo(session, run, lost_step, STEP_LOST)
    # The state after it counts no more; a step begins with the state of the last step that has one.
    lost_step.state_json = None
    take_back_from_step(session, lost_step.id)
    append_event(
        session,
        run.id,
        RunEventType.NODE_END,
        {
            "node": lost_step.node,
            "step_id": str(lost_step.id),
            "status": lost_step.status,
            "usage": usage_of(lost_step.usage_json),
        },
        step_id=lost_step.id,
    )
    return lost_step


def last_saved_state(session: Session, run: RunRow) -> bytes | None:
    """The workflow state after the last step of the run that saved one."""
    return session.scalar(
        select(RunStepRow.state_json)
        .where(RunStepRow.run_id == run.id, RunStepRow.state_json.is_not(None))
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )
