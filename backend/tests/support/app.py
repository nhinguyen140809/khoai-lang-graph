"""An app for a test, opened with the same resources as the app that serves."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from khoailanggraph.composition.container import container_of
from khoailanggraph.main import app_resources, create_app
from khoailanggraph.modules.execution.adapters import job_handlers

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

    from fastapi import FastAPI

    from khoailanggraph.composition.settings import Settings
    from khoailanggraph.shared.jobs import JobHandler, JobKind


@asynccontextmanager
async def open_app(settings: Settings) -> AsyncIterator[FastAPI]:
    """The app of these settings with its engines, session factory and run executor open."""
    application = create_app(settings)
    async with app_resources(application):
        yield application


def job_handlers_of(app: FastAPI) -> Mapping[JobKind, JobHandler]:
    """The handlers that a worker beside this app would do its jobs with, built the same way."""
    container = container_of(app)
    return job_handlers(
        container.sync_engine(),
        container.run_job_dependencies(),
        container.reply_job_dependencies(),
        container.settings().database,
    )
