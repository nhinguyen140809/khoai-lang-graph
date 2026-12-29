"""What a request hands to the server to go on after its response: the walk of a run, the reply
to a message, or the summary of a thread after a reply. A worker does it, or this process with the
executor that the app opened."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.execution.infrastructure.replies.reply_jobs import enqueue_reply
from khoailanggraph.modules.execution.infrastructure.replies.replying import (
    ReplyProcess,
    message_replies,
)
from khoailanggraph.modules.execution.infrastructure.replies.thread_summaries import (
    enqueue_thread_summary,
    summarize_thread_in,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import enqueue_run
from khoailanggraph.modules.runs.adapters import RunDispatcher, RunExecutionMode

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
    from khoailanggraph.modules.execution.application.replies.thread_summary import (
        ThreadSummaryJob,
    )
    from khoailanggraph.modules.execution.infrastructure.executor import RunExecutor
    from khoailanggraph.modules.execution.infrastructure.in_process_jobs import InProcessJobs
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        ReplyJobDependencies,
        RunJobDependencies,
    )
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.shared.jobs import Claim
    from khoailanggraph.shared.kernel.aggregate_ids import RunId

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class BackgroundRunDispatcher(RunDispatcher):
    """Starts the work that a request leaves to the server."""

    run_job_dependencies: RunJobDependencies
    reply_job_dependencies: ReplyJobDependencies
    engine: Engine
    open_session: Callable[[], AsyncSession]
    executor: RunExecutor
    # The runs and the replies that this process does itself, in every mode but `worker`.
    in_process: InProcessJobs
    # The replies that are being written: the event loop keeps no task alive by itself.
    reply_tasks: set[asyncio.Task[None]]

    async def commit_and_start(
        self, session: AsyncSession, run_id: RunId, resume_interrupt: UUID | None = None
    ) -> None:
        """Commit what the request wrote and start the walk of its run, which reads those rows: by
        a worker, in the background of this process, or waited for in inline mode."""
        if self.run_job_dependencies.runs.run_execution == RunExecutionMode.WORKER:
            enqueue_run(session, run_id, resume_interrupt)
            await session.commit()
            return
        claim = self.in_process.own_run(session, run_id, resume_interrupt)
        await session.commit()
        await self.executor.submit(lambda: self.in_process.walk(claim))

    async def commit_and_summarize(self, session: AsyncSession, job: ThreadSummaryJob) -> None:
        """Commit what the reply wrote and bring the summary of its thread up to date, which reads
        those rows: by a worker, on a thread of this process, or waited for in inline mode."""
        if self.reply_job_dependencies.runs.run_execution == RunExecutionMode.WORKER:
            enqueue_thread_summary(session, job)
            await session.commit()
            return
        await session.commit()
        clients = self.reply_job_dependencies.model_clients()
        await self.executor.submit(lambda: _summarize_or_log(self.engine, job, clients))

    async def commit_and_reply(self, session: AsyncSession, job: ReplyJob) -> None:
        """Commit what the request wrote and start the reply to its message, which reads those
        rows: by a worker, as a task of this process, or waited for in inline mode."""
        if self.reply_job_dependencies.runs.run_execution == RunExecutionMode.WORKER:
            enqueue_reply(session, job)
            await session.commit()
            return
        claim = self.in_process.own_reply(session, job)
        await session.commit()
        process = ReplyProcess(
            self.reply_job_dependencies.runs,
            self.reply_job_dependencies.usage,
            self.reply_job_dependencies.assistant,
            self.reply_job_dependencies.model_clients(),
            self.open_session,
            self.commit_and_start,
            self.commit_and_reply,
            self.commit_and_summarize,
        )
        reply = _reply_while_owned(
            self.in_process, claim, message_replies(process).reply_to_message(job)
        )
        if self.executor.inline:
            await reply
            return
        task = asyncio.create_task(reply)
        self.reply_tasks.add(task)
        task.add_done_callback(self.reply_tasks.discard)


async def _reply_while_owned(
    in_process: InProcessJobs, claim: Claim, reply: Coroutine[object, object, None]
) -> None:
    """Write the reply while this process renews the lease of its job."""
    async with in_process.replying(claim):
        await reply


def _summarize_or_log(engine: Engine, job: ThreadSummaryJob, clients: ModelClients) -> None:
    """Bring the summary of the thread up to date; a failure is logged, since nothing waits for a
    summary and the readers go on reading the messages word for word."""
    try:
        summarize_thread_in(engine, job, clients)
    except Exception:
        logger.exception("thread summary not made", thread_id=str(job.thread_id))
