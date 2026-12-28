"""The worker process: walks the runs and answers the messages that the API enqueued.

    uv run python -m khoailanggraph.worker

Any number of them may run beside the API, each on the same database.
"""

from __future__ import annotations

import signal
from typing import TYPE_CHECKING

import structlog
from dependency_injector import providers

import khoailanggraph.composition.table_registry  # noqa: F401 - registers every table
from khoailanggraph.composition.file_deletion_jobs import (
    file_deletion_handlers,
    file_deletion_limits,
)
from khoailanggraph.composition.process_container import ProcessContainer
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.execution.adapters import (
    REPLY_JOB,
    RUN_JOB,
    THREAD_SUMMARY_JOB,
    job_handlers,
)
from khoailanggraph.modules.model_access.adapters import turn_off_langsmith
from khoailanggraph.modules.runs.adapters import RunExecutionMode
from khoailanggraph.shared.database.db import loggable_database_url
from khoailanggraph.shared.jobs import SqlJobQueue, Worker, WorkerLimits
from khoailanggraph.shared.observability.logging import configure_logging
from khoailanggraph.shared.observability.tracing import configure_tracing

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy import Engine

    from khoailanggraph.shared.jobs import JobHandler, JobKind
    from khoailanggraph.shared.settings.worker import WorkerSettings

logger = structlog.get_logger(__name__)

# The name of this process in the traces.
SERVICE_NAME = "khoai-worker"


def build_worker(
    engine: Engine, handlers: Mapping[JobKind, JobHandler], limits: WorkerSettings
) -> Worker:
    """A worker with the handler of each kind of job, within the limits of the settings."""
    return Worker(
        SqlJobQueue(engine),
        handlers,
        WorkerLimits(
            concurrency={
                RUN_JOB: limits.worker_max_runs,
                REPLY_JOB: limits.worker_max_assistant_turns,
                THREAD_SUMMARY_JOB: limits.worker_max_thread_summaries,
                **file_deletion_limits(limits.worker_max_file_deletions),
            },
            lease=limits.worker_lease,
            poll_interval=limits.worker_poll_interval,
            max_failures=limits.worker_max_failures,
            retry_delay=limits.worker_retry_delay,
            shutdown_timeout=limits.worker_shutdown_timeout,
        ),
    )


def merged_handlers(
    *groups: Mapping[JobKind, JobHandler],
) -> Mapping[JobKind, JobHandler]:
    """The handlers of every group, one for each kind of job."""
    return {kind: handler for group in groups for kind, handler in group.items()}


class WorkerContainer(ProcessContainer):
    """What the worker process builds from its settings."""

    run_handlers = providers.Singleton(
        job_handlers,
        ProcessContainer.sync_engine,
        ProcessContainer.run_job_dependencies,
        ProcessContainer.reply_job_dependencies,
        ProcessContainer.settings.provided.database,
    )
    file_handlers = providers.Singleton(
        file_deletion_handlers, ProcessContainer.settings.provided.storage
    )
    handlers = providers.Singleton(merged_handlers, run_handlers, file_handlers)
    worker = providers.Singleton(
        build_worker,
        ProcessContainer.sync_engine,
        handlers,
        ProcessContainer.settings.provided.worker,
    )


def main() -> None:
    """Work until the process is told to stop (SIGTERM or Ctrl+C)."""
    settings = get_settings()
    configure_logging(settings.logging.log_level, settings.logging.log_format)
    turn_off_langsmith()
    stop_tracing = configure_tracing(SERVICE_NAME, settings.tracing.options())
    if settings.runs.run_execution != RunExecutionMode.WORKER:
        logger.warning("the API walks the runs itself", run_execution=settings.runs.run_execution)
    container = WorkerContainer(settings=settings)
    container.model_registry()  # refuses to start on a models config that is not valid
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
