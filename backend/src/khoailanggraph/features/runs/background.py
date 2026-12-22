"""What a request hands to the server to go on after it has answered: the walk of a run, or the
answer to a message. A worker does it, or this process with the executor that the app opened."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.features.runs.answering import Answer, AnswerContext, answer_message
from khoailanggraph.features.runs.assistant_turn_jobs import enqueue_assistant_turn
from khoailanggraph.features.runs.jobs import enqueue_run, run_job
from khoailanggraph.settings import RunExecution

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.runs.executor import RunExecutor
    from khoailanggraph.features.runs.job_dependencies import (
        ReplyJobDependencies,
        RunJobDependencies,
    )


@dataclass(frozen=True)
class RunDispatcher:
    """Starts the work that a request leaves to the server."""

    run_job_dependencies: RunJobDependencies
    reply_job_dependencies: ReplyJobDependencies
    engine: Engine
    open_session: Callable[[], AsyncSession]
    executor: RunExecutor
    # The answers that are being written: the event loop keeps no task alive by itself.
    answers: set[asyncio.Task[None]]

    async def commit_and_start(
        self, session: AsyncSession, run_id: UUID, resume_interrupt: UUID | None = None
    ) -> None:
        """Commit what the request wrote and start the walk of its run, which reads those rows: by
        a worker, in the background of this process, or waited for in inline mode."""
        if self.run_job_dependencies.runs.run_execution == RunExecution.WORKER:
            enqueue_run(session, run_id, resume_interrupt)
            await session.commit()
            return
        await session.commit()
        await self.executor.submit(
            lambda: run_job(
                self.engine, run_id, self.run_job_dependencies, resume_interrupt=resume_interrupt
            )
        )

    async def commit_and_answer(self, session: AsyncSession, answer: Answer) -> None:
        """Commit what the request wrote and start the answer to its message, which reads those
        rows: by a worker, as a task of this process, or waited for in inline mode."""
        if self.reply_job_dependencies.runs.run_execution == RunExecution.WORKER:
            enqueue_assistant_turn(session, answer)
            await session.commit()
            return
        await session.commit()
        context = AnswerContext(
            self.reply_job_dependencies.runs,
            self.reply_job_dependencies.assistant,
            self.reply_job_dependencies.model_clients(),
            self.open_session,
            self.commit_and_start,
            self.commit_and_answer,
        )
        job = answer_message(context, answer)
        if self.executor.inline:
            await job
            return
        task = asyncio.create_task(job)
        self.answers.add(task)
        task.add_done_callback(self.answers.discard)
