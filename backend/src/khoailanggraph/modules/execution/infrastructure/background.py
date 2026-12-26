"""What a request hands to the server to go on after its response: the walk of a run, or the
reply to a message. A worker does it, or this process with the executor that the app opened."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.replies.reply_jobs import enqueue_reply
from khoailanggraph.modules.execution.infrastructure.replies.replying import (
    ReplyProcess,
    message_replies,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import enqueue_run, run_job
from khoailanggraph.modules.runs.adapters import RunDispatcher, RunExecutionMode

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
    from khoailanggraph.modules.execution.infrastructure.executor import RunExecutor
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        ReplyJobDependencies,
        RunJobDependencies,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


@dataclass(frozen=True)
class BackgroundRunDispatcher(RunDispatcher):
    """Starts the work that a request leaves to the server."""

    run_job_dependencies: RunJobDependencies
    reply_job_dependencies: ReplyJobDependencies
    engine: Engine
    open_session: Callable[[], AsyncSession]
    executor: RunExecutor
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
        await session.commit()
        await self.executor.submit(
            lambda: run_job(
                self.engine, run_id, self.run_job_dependencies, resume_interrupt=resume_interrupt
            )
        )

    async def commit_and_reply(self, session: AsyncSession, job: ReplyJob) -> None:
        """Commit what the request wrote and start the reply to its message, which reads those
        rows: by a worker, as a task of this process, or waited for in inline mode."""
        if self.reply_job_dependencies.runs.run_execution == RunExecutionMode.WORKER:
            enqueue_reply(session, job)
            await session.commit()
            return
        await session.commit()
        process = ReplyProcess(
            self.reply_job_dependencies.runs,
            self.reply_job_dependencies.usage,
            self.reply_job_dependencies.assistant,
            self.reply_job_dependencies.model_clients(),
            self.open_session,
            self.commit_and_start,
            self.commit_and_reply,
        )
        reply = message_replies(process).reply_to_message(job)
        if self.executor.inline:
            await reply
            return
        task = asyncio.create_task(reply)
        self.reply_tasks.add(task)
        task.add_done_callback(self.reply_tasks.discard)
