"""The walks of the runs and the replies of the assistant that an API process does itself, in every
mode but `worker`.

Each has a job with a lease, as in `worker` mode, but the process that took the request owns the
job from the start and does it itself. A process that stops leaves its jobs to run out, and an API
process in `background` mode takes them over then. So any number of processes share one database:
none of them touches a run whose walker still renews its lease."""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.job_kinds import REPLY_JOB, RUN_JOB
from khoailanggraph.modules.execution.infrastructure.replies.reply_jobs import (
    ReplyJobHandler,
    reply_payload,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import (
    RunJobHandler,
    enqueue_run,
    run_payload,
)
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.jobs import Worker

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        ReplyJobDependencies,
        RunJobDependencies,
    )
    from khoailanggraph.shared.jobs import Claim, JobQueue, WorkerLimits
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.settings import DatabaseSettings


class InProcessJobs:
    """The jobs of the runs and the replies that this process does itself, each owned from the
    start and with its lease renewed while it is done. In `background` mode it also takes over the
    jobs whose process stopped, once their lease has run out."""

    def __init__(  # noqa: PLR0913 - one argument per dependency of the jobs
        self,
        *,
        queue: JobQueue,
        engine: Engine,
        run_dependencies: RunJobDependencies,
        reply_dependencies: ReplyJobDependencies,
        database: DatabaseSettings,
        limits: WorkerLimits,
    ) -> None:
        self._follow_ups = threading.local()
        handlers = {
            RUN_JOB: RunJobHandler(engine, run_dependencies, start_next=self._start_follow_up),
            REPLY_JOB: ReplyJobHandler(reply_dependencies, database),
        }
        self._worker = Worker(queue, handlers, limits)
        self._engine = engine
        self._taking_over: threading.Thread | None = None

    def own_run(
        self, session: Session | AsyncSession, run_id: RunId, resume_interrupt: UUID | None = None
    ) -> Claim:
        """Write the job of a run in the transaction of the session, owned by this process; walk
        it with `walk` once the session has committed."""
        return self._worker.enqueue_owned(session, RUN_JOB, run_payload(run_id, resume_interrupt))

    def own_run_now(self, run_id: RunId) -> Claim:
        """Own the job of a run that has none, such as a run queued before its process stopped."""
        with make_sync_session_factory(self._engine).begin() as session:
            return self.own_run(session, run_id)

    def walk(self, claim: Claim) -> None:
        """Walk the run of the job, then the run that its pending messages started, and so on."""
        self._follow_ups.claims = [claim]
        while self._follow_ups.claims:
            self._worker.do_owned(self._follow_ups.claims.pop(0))

    def own_reply(self, session: AsyncSession, job: ReplyJob) -> Claim:
        """Write the job of a reply in the transaction of the session, owned by this process."""
        return self._worker.enqueue_owned(session, REPLY_JOB, reply_payload(job))

    @asynccontextmanager
    async def replying(self, claim: Claim) -> AsyncIterator[None]:
        """Renew the lease of the job of a reply while the event loop writes it."""
        async with self._worker.holding(claim):
            yield

    def take_over_stopped_jobs(self) -> None:
        """Do, in the background, the jobs whose process stopped renewing their lease."""
        self._taking_over = threading.Thread(
            target=self._worker.run, daemon=True, name="job-takeover"
        )
        self._taking_over.start()

    def close(self) -> None:
        """Take over no more jobs and stop renewing the leases."""
        self._worker.stop()
        taking_over = self._taking_over
        if taking_over is not None:
            taking_over.join()
        self._worker.close()

    def _start_follow_up(self, session: Session, run_id: RunId) -> None:
        claims: list[Claim] | None = getattr(self._follow_ups, "claims", None)
        if claims is None:
            # A run taken over from a stopped process: the thread that took it walks no follow-up,
            # so the job waits for the next claim.
            enqueue_run(session, run_id)
            return
        claims.append(self.own_run(session, run_id))
