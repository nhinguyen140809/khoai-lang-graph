"""FastAPI application factory.

Importing this module reads the settings, and with them `backend/.env`; the module-level `app`
at the bottom therefore does that much at import. Every other side effect — the engines, the
schema of a dev database, the recovery of interrupted runs — waits for the lifespan.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text

import khoailanggraph.api.models_registry  # noqa: F401 - registers every table
from khoailanggraph.api import rate_limit
from khoailanggraph.api.errors import (
    app_error_handler,
    request_validation_handler,
    unhandled_error_handler,
)
from khoailanggraph.api.request_context import request_context_middleware
from khoailanggraph.api.router import api_router
from khoailanggraph.api.session import session_middleware
from khoailanggraph.features.runs import recover_runs
from khoailanggraph.features.runs.executor import RunExecutor, run_job
from khoailanggraph.llm import configure_models, load_registry, turn_off_langsmith
from khoailanggraph.platform.app_state import (
    has_started,
    session_factory_of,
    settings_of,
    sync_engine_of,
)
from khoailanggraph.platform.db import (
    creates_schema_at_start,
    ensure_schema,
    loggable_database_url,
    make_async_engine,
    make_session_factory,
    make_sync_engine,
)
from khoailanggraph.platform.http.rate_limit import make_limiter
from khoailanggraph.settings import (
    SCHEMA_ON_START,
    AppEnv,
    RunExecution,
    Settings,
    get_settings,
)
from khoailanggraph.shared.observability.logging import configure_logging
from khoailanggraph.shared.observability.tracing import configure_tracing
from khoailanggraph.shared.types.errors import AppError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = structlog.get_logger(__name__)

# The name of this process in the traces.
SERVICE_NAME = "khoai-api"


def readiness_check(settings: Settings) -> None:
    """Raise when the process is up but the config of its models is missing or not valid."""
    load_registry(settings.llm)


@asynccontextmanager
async def app_resources(app: FastAPI) -> AsyncIterator[None]:
    """Open what the requests and the runs of the app share, from its settings: the access to the
    models, the engines, the session factory and the run executor; dispose the engines at the
    end."""
    settings = settings_of(app)
    configure_models(settings.llm)
    engine = make_async_engine(settings.database)
    sync_engine = make_sync_engine(settings.database)
    if settings.app.app_env in SCHEMA_ON_START and creates_schema_at_start(settings.database):
        await ensure_schema(engine)
    app.state.sync_engine = sync_engine
    app.state.session_factory = make_session_factory(engine)
    app.state.rate_limiter = make_limiter(settings.rate_limits, app.state.session_factory)
    app.state.executor = RunExecutor(settings.runs.run_execution)
    app.state.answers = set()
    try:
        yield
    finally:
        await engine.dispose()
        sync_engine.dispose()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Check the stores, open the resources of the app and start the queued runs; on shutdown,
    wait for the running jobs before the resources close."""
    settings = settings_of(app)
    configure_logging(settings.logging.log_level, settings.logging.log_format)
    turn_off_langsmith()
    stop_tracing = configure_tracing(SERVICE_NAME, settings.tracing.options())
    readiness_check(settings)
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
            app.state.executor.wait()
            stop_tracing()
            logger.info("khoailanggraph backend stopped")


async def start_pending_runs(app: FastAPI) -> None:
    """Close the runs a stop of the process left in a step and start the queued ones. When that
    fails, the app still serves and the runs stay as they were until the next start."""
    engine, settings = sync_engine_of(app), settings_of(app)
    if settings.runs.run_execution == RunExecution.WORKER:
        return  # this process walks no run
    try:
        queued = recover_runs(engine)
    except Exception:
        logger.exception("the runs left by the last stop were not recovered")
        return
    for run_id in queued:
        await app.state.executor.submit(lambda run_id=run_id: run_job(engine, run_id, settings))


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app; importing this module runs no server, no I/O."""
    resolved = settings if settings is not None else get_settings()
    # The interactive docs are developer tooling: served outside production
    # by default, absent in production unless explicitly enabled (§security).
    docs_on = resolved.http.api_docs_enabled
    if docs_on is None:
        docs_on = resolved.app.app_env != AppEnv.PRODUCTION
    app = FastAPI(
        title="Khoailanggraph API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )
    app.state.settings = resolved

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        """Answer only when the backing stores are reachable: the config file and, once the
        lifespan has built one, a session on the database."""
        readiness_check(resolved)
        if has_started(app):
            async with session_factory_of(app)() as session:
                await session.execute(text("SELECT 1"))
        return {"status": "ready"}

    rate_limit.install(app)  # inside the session middleware: it needs the user
    app.middleware("http")(session_middleware)
    # Added last, so it runs first: every line logged while serving carries the request id.
    app.middleware("http")(request_context_middleware)
    app.include_router(api_router)

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
    return app


app = create_app()
