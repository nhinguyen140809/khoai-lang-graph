"""What a request hands to the server to go on after it has answered: the executor of the runs and
the engine its jobs write with, both opened with the application."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs.executor import RunExecutor, run_job

if TYPE_CHECKING:
    from uuid import UUID

    from fastapi import FastAPI
    from sqlalchemy import Engine

    from khoailanggraph.settings import Settings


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


async def start_job(app: FastAPI, run_id: UUID, resume_interrupt: UUID | None = None) -> None:
    """Start the job of a run: it goes on in the background, or is waited for in inline mode."""
    engine = sync_engine_of(app)
    settings = settings_of(app)
    await executor_of(app).submit(
        lambda: run_job(engine, run_id, settings, resume_interrupt=resume_interrupt)
    )
