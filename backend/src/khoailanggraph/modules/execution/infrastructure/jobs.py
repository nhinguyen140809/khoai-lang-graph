"""The runs as jobs of a worker: what a request writes to have a run walked, and how the worker
walks it, from its start or from where a stopped worker left it."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import select

from khoailanggraph.modules.execution.infrastructure.job_kinds import RUN_JOB
from khoailanggraph.modules.execution.infrastructure.recovery import fail_stopped_run
from khoailanggraph.modules.execution.infrastructure.run_execution import RunExecution
from khoailanggraph.modules.runs import InterruptStatus, run_store
from khoailanggraph.modules.runs.infrastructure.tables import HumanDecisionRow, InterruptRow
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.jobs import JobHandler, enqueue
from khoailanggraph.shared.types.aggregate_ids import RunId
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.execution.infrastructure.job_dependencies import RunJobDependencies
    from khoailanggraph.modules.runs import Run, RunStore
    from khoailanggraph.shared.jobs import Claim

GIVEN_UP = "The run was started again several times, and each time it stopped before its end."

logger = structlog.get_logger(__name__)


def enqueue_run(
    session: Session | AsyncSession, run_id: RunId, resume_interrupt: UUID | None = None
) -> None:
    """Have a worker walk a run, or walk on from the answer to a review."""
    interrupt = str(resume_interrupt) if resume_interrupt is not None else None
    enqueue(session, RUN_JOB, {"run_id": str(run_id), "interrupt_id": interrupt})


def run_job(
    engine: Engine,
    run_id: RunId,
    dependencies: RunJobDependencies,
    *,
    resume_interrupt: UUID | None = None,
) -> None:
    """The job of a run: walk it, then walk the run that its pending messages started, and so on."""
    current: RunId | None = run_id
    resume = resume_interrupt
    while current is not None:
        # Every line logged while the run walks carries its id.
        with structlog.contextvars.bound_contextvars(run_id=str(current)):
            current = RunExecution(engine, current, dependencies).execute(resume)
        resume = None


class RunJobHandler(JobHandler):
    """Walks the run of a job to its end or to its next review."""

    def __init__(self, engine: Engine, dependencies: RunJobDependencies) -> None:
        self._engine = engine
        self._dependencies = dependencies

    def run(self, claim: Claim) -> None:  # noqa: D102 - see JobHandler
        run_id, interrupt_id = _ids_of(claim)
        with structlog.contextvars.bound_contextvars(run_id=str(run_id)):
            if not self._has_work(claim):
                logger.info("the run of the job has nothing to do")
                return
            RunExecution(
                self._engine,
                run_id,
                self._dependencies,
                guard=claim.guard,
                start_next=enqueue_run,
            ).execute(interrupt_id)

    def gave_up(self, claim: Claim, error: str) -> None:  # noqa: ARG002, D102 - see JobHandler
        with make_sync_session_factory(self._engine)() as session:
            claim.guard(session)
            runs = run_store(session)
            run = _run_to_walk(session, runs, claim)
            if run is not None:
                fail_stopped_run(session, runs, run, GIVEN_UP)
                session.commit()

    def _has_work(self, claim: Claim) -> bool:
        with make_sync_session_factory(self._engine)() as session:
            claim.guard(session)
            runs = run_store(session)
            run = _run_to_walk(session, runs, claim)
            if run is None:
                return False
            asked = session.scalar(
                select(InterruptRow.id).where(
                    InterruptRow.run_id == run.id, InterruptRow.status == InterruptStatus.PENDING
                )
            )
            if asked is not None:
                # The worker stopped after it stored the review and before it paused the run.
                run.pause()
                runs.save(run)
                session.commit()
            return asked is None


def _ids_of(claim: Claim) -> tuple[RunId, UUID | None]:
    interrupt = claim.payload["interrupt_id"]
    return RunId(UUID(str(claim.payload["run_id"]))), None if interrupt is None else UUID(
        str(interrupt)
    )


def _run_to_walk(session: Session, runs: RunStore, claim: Claim) -> Run | None:
    """The run of the job, or None when the job is over: the run ended or waits for the user, or the
    user has answered a review since, which made a job of its own."""
    run_id, interrupt_id = _ids_of(claim)
    run = runs.locked(run_id)
    if run is None or run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
        return None
    last_answered = session.scalar(
        select(HumanDecisionRow.interrupt_id)
        .where(HumanDecisionRow.run_id == run_id, HumanDecisionRow.decided_by.is_not(None))
        .order_by(HumanDecisionRow.created_at.desc())
        .limit(1)
    )
    return run if last_answered == interrupt_id else None
