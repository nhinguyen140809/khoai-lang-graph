"""What a request hands to the server to go on after it has answered: the walk of a run, or the
answer to a message. A worker does it, or this process with the executor that the app opened."""

from __future__ import annotations

import asyncio
from functools import partial
from typing import TYPE_CHECKING

from khoailanggraph.features.runs.answering import Answer, AnswerContext, answer_message
from khoailanggraph.features.runs.assistant_turn_jobs import enqueue_assistant_turn
from khoailanggraph.features.runs.executor import RunExecutor, run_job
from khoailanggraph.features.runs.jobs import enqueue_run
from khoailanggraph.settings import RunExecution

if TYPE_CHECKING:
    from uuid import UUID

    from fastapi import FastAPI
    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.settings import Settings


_TASKS_ATTRIBUTE = "answer_tasks"


def settings_of(app: FastAPI) -> Settings:
    """The settings the app was created with."""
    settings: Settings = app.state.settings
    return settings


def sync_engine_of(app: FastAPI) -> Engine:
    """The engine the jobs of the runs write with."""
    engine: Engine = app.state.sync_engine
    return engine


def executor_of(app: FastAPI) -> RunExecutor:
    """The executor of the runs."""
    executor: RunExecutor = app.state.executor
    return executor


async def commit_and_start(
    app: FastAPI, session: AsyncSession, run_id: UUID, resume_interrupt: UUID | None = None
) -> None:
    """Commit what the request wrote and start the walk of its run, which reads those rows: by a
    worker, in the background of this process, or waited for in inline mode."""
    engine = sync_engine_of(app)
    settings = settings_of(app)
    if settings.runs.run_execution == RunExecution.WORKER:
        enqueue_run(session, run_id, resume_interrupt)
        await session.commit()
        return
    await session.commit()
    await executor_of(app).submit(
        lambda: run_job(engine, run_id, settings, resume_interrupt=resume_interrupt)
    )


async def commit_and_answer(app: FastAPI, session: AsyncSession, answer: Answer) -> None:
    """Commit what the request wrote and start the answer to its message, which reads those rows:
    by a worker, as a task of this process, or waited for in inline mode."""
    settings = settings_of(app)
    if settings.runs.run_execution == RunExecution.WORKER:
        enqueue_assistant_turn(session, answer)
        await session.commit()
        return
    await session.commit()
    context = AnswerContext(
        settings.runs,
        settings.assistant,
        app.state.session_factory,
        partial(commit_and_start, app),
        partial(commit_and_answer, app),
    )
    job = answer_message(context, answer)
    if executor_of(app).inline:
        await job
        return
    tasks: set[asyncio.Task[None]] = getattr(app.state, _TASKS_ATTRIBUTE, set())
    setattr(app.state, _TASKS_ATTRIBUTE, tasks)
    task = asyncio.create_task(job)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
