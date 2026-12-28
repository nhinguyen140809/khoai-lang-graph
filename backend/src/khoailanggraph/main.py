"""FastAPI application factory.

Importing this module reads the settings, and with them `backend/.env`; the module-level `app`
at the bottom therefore does that much at import. Every other side effect — the engines, the
schema of a dev database, the recovery of interrupted runs — waits for the lifespan.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import partial
from typing import TYPE_CHECKING

import structlog
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text

import khoailanggraph.composition.table_registry  # noqa: F401 - registers every table
from khoailanggraph.api.errors import (
    app_error_handler,
    request_validation_handler,
    unhandled_error_handler,
)
from khoailanggraph.api.openapi import ErrorDocumentingApp
from khoailanggraph.api.request_context import request_context_middleware
from khoailanggraph.api.router import unmatched_router, v1_router
from khoailanggraph.composition.container import AppContainer, container_of, keep_container
from khoailanggraph.composition.settings import Settings, get_settings
from khoailanggraph.modules.execution.adapters import recover_runs
from khoailanggraph.modules.model_access.adapters import turn_off_langsmith
from khoailanggraph.modules.runs.adapters import RunExecutionMode
from khoailanggraph.shared.database.db import (
    creates_schema_at_start,
    ensure_schema,
    loggable_database_url,
)
from khoailanggraph.shared.http.session.session_reading import session_middleware
from khoailanggraph.shared.http.state.app_state import (
    has_started,
    mark_started,
    platform_settings_of,
    session_factory_of,
)
from khoailanggraph.shared.observability.logging import configure_logging
from khoailanggraph.shared.observability.tracing import configure_tracing
from khoailanggraph.shared.settings import SCHEMA_ON_START, AppEnv
from khoailanggraph.shared.types.errors import AppError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

logger = structlog.get_logger(__name__)

# The name of this process in the traces.
SERVICE_NAME = "khoai-api"


def readiness_check(app: FastAPI) -> None:
    """Raise when the process is up but the config of its models, read once, is not valid."""
    container_of(app).model_registry()


@asynccontextmanager
async def app_resources(app: FastAPI) -> AsyncIterator[None]:
    """Open the engines that the requests and the runs of the app share, from its settings, and
    dispose them at the end."""
    settings = platform_settings_of(app)
    container = container_of(app)
    engine = container.async_engine()
    container.init_resources()
    try:
        if settings.app.app_env in SCHEMA_ON_START and creates_schema_at_start(settings.database):
            await ensure_schema(engine)
        mark_started(app)
        yield
    finally:
        await engine.dispose()
        container.shutdown_resources()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Check the stores, open the resources of the app and start the queued runs; on shutdown,
    wait for the running jobs before the resources close."""
    settings = platform_settings_of(app)
    configure_logging(settings.logging.log_level, settings.logging.log_format)
    turn_off_langsmith()
    stop_tracing = configure_tracing(SERVICE_NAME, settings.tracing.options())
    readiness_check(app)
    async with app_resources(app):
        await start_pending_runs(app)
        structlog.contextvars.bind_contextvars(app_env=settings.app.app_env)
        logger.info(
            "khoailanggraph backend started",
            env=settings.app.app_env,
            database=loggable_database_url(settings.database),
        )
        try:
            yield
        finally:
            container_of(app).executor().wait()
            container_of(app).in_process_jobs().close()
            stop_tracing()
            logger.info("khoailanggraph backend stopped")


async def start_pending_runs(app: FastAPI) -> None:
    """Close the runs without a job that a stop of the process left in a step and start the queued
    ones; in `background` mode, also take over the jobs whose process stopped renewing their lease.
    When the recovery fails, the app still serves and the runs stay as they were until the next
    start."""
    container = container_of(app)
    engine, run_job_dependencies = container.sync_engine(), container.run_job_dependencies()
    mode = run_job_dependencies.runs.run_execution
    if mode == RunExecutionMode.WORKER:
        return  # this process walks no run
    in_process = container.in_process_jobs()
    if mode == RunExecutionMode.BACKGROUND:
        in_process.take_over_stopped_jobs()
    try:
        queued = recover_runs(engine)
    except Exception:
        logger.exception("the runs left by the last stop were not recovered")
        return
    executor = container.executor()
    for run_id in queued:
        await executor.submit(partial(in_process.walk, in_process.own_run_now(run_id)))


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app; importing this module runs no server, no I/O."""
    resolved = settings if settings is not None else get_settings()
    # The interactive docs are developer tooling: served outside production
    # by default, absent in production unless explicitly enabled (§security).
    docs_on = resolved.http.api_docs_enabled
    if docs_on is None:
        docs_on = resolved.app.app_env != AppEnv.PRODUCTION
    app = ErrorDocumentingApp(
        title="Khoailanggraph API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )
    keep_container(app, AppContainer(settings=resolved))

    @app.get("/health")
    async def health() -> dict[str, str]:  # noqa: RUF029 - FastAPI runs a sync one in a thread
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        """Answer only when the backing stores are reachable: the config file and, once the
        lifespan has built one, a session on the database."""
        readiness_check(app)
        if has_started(app):
            async with session_factory_of(app)() as session:
                await session.execute(text("SELECT 1"))
        return {"status": "ready"}

    app.middleware("http")(session_middleware)
    # Added last, so it runs first: every line logged while serving carries the request id.
    app.middleware("http")(request_context_middleware)
    app.include_router(v1_router)
    app.include_router(unmatched_router)

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
    return app


app = create_app()
