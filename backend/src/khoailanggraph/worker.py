"""The worker process: walks the runs and answers the messages that the API enqueued.

    uv run python -m khoailanggraph.worker

Any number of them may run beside the API, each on the same database.
"""

from __future__ import annotations

import signal
from typing import TYPE_CHECKING

import structlog
from dependency_injector import containers, providers

import khoailanggraph.api.models_registry  # noqa: F401 - registers every table
from khoailanggraph.features.runs import ASSISTANT_TURN_JOB, RUN_JOB, job_handlers
from khoailanggraph.llm import load_registry, turn_off_langsmith
from khoailanggraph.platform.db import loggable_database_url, open_sync_engine
from khoailanggraph.platform.jobs import SqlJobQueue, Worker, WorkerLimits
from khoailanggraph.settings import RunExecution, Settings, get_settings
from khoailanggraph.shared.observability.logging import configure_logging
from khoailanggraph.shared.observability.tracing import configure_tracing

if TYPE_CHECKING:
    from sqlalchemy import Engine

logger = structlog.get_logger(__name__)

# The name of this process in the traces.
SERVICE_NAME = "khoai-worker"


def build_worker(engine: Engine, settings: Settings) -> Worker:
    """A worker with the handler of each kind of job."""
    limits = settings.worker
    return Worker(
        SqlJobQueue(engine),
        job_handlers(engine, settings),
        WorkerLimits(
            concurrency={
                RUN_JOB: limits.worker_max_runs,
                ASSISTANT_TURN_JOB: limits.worker_max_assistant_turns,
            },
            lease=limits.worker_lease,
            poll_interval=limits.worker_poll_interval,
            max_failures=limits.worker_max_failures,
            retry_delay=limits.worker_retry_delay,
            shutdown_timeout=limits.worker_shutdown_timeout,
        ),
    )


class WorkerContainer(containers.DeclarativeContainer):
    """The parts of the worker process, built from its settings."""

    settings = providers.Dependency(instance_of=Settings)
    sync_engine = providers.Resource(open_sync_engine, settings.provided.database)
    worker = providers.Singleton(build_worker, sync_engine, settings)


def main() -> None:
    """Work until the process is told to stop (SIGTERM or Ctrl+C)."""
    settings = get_settings()
    configure_logging(settings.logging.log_level, settings.logging.log_format)
    turn_off_langsmith()
    stop_tracing = configure_tracing(SERVICE_NAME, settings.tracing.options())
    load_registry(settings.llm)  # refuses to start on a models config that is not valid
    if settings.runs.run_execution != RunExecution.WORKER:
        logger.warning("the API walks the runs itself", run_execution=settings.runs.run_execution)
    container = WorkerContainer(settings=settings)
    container.init_resources()
    worker = container.worker()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signal_number, lambda _number, _frame: worker.stop())
    logger.info("worker database", database=loggable_database_url(settings.database))
    try:
        worker.run()
    finally:
        stop_tracing()
        container.shutdown_resources()


if __name__ == "__main__":
    main()
