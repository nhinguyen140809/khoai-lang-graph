"""The worker process, which walks the runs and answers messages if RUN_EXECUTION is `worker`."""

from __future__ import annotations

from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.quantities.duration import Duration
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import EnvSettings


class WorkerSettings(EnvSettings):
    """How much a worker does at once, and how long it waits."""

    # The runs, and beside them the answers of the assistant, at the same time.
    worker_max_runs: Annotated[PositiveInt, InFile("worker.max_concurrent.runs")]
    worker_max_assistant_turns: Annotated[
        PositiveInt, InFile("worker.max_concurrent.assistant_turns")
    ]
    # The deletions of stored files at the same time.
    worker_max_file_deletions: Annotated[
        PositiveInt, InFile("worker.max_concurrent.file_deletions")
    ]
    # The summaries of long threads at the same time.
    worker_max_thread_summaries: Annotated[
        PositiveInt, InFile("worker.max_concurrent.thread_summaries")
    ]
    # A worker that is silent for this long loses its jobs to another one.
    worker_lease: Annotated[Duration, InFile("worker.job.lease")]
    # Added to the wait for an answer, so it is short; a look is one query on an index.
    worker_poll_interval: Annotated[Duration, InFile("worker.poll_interval")]
    # A job that failed, or whose worker stopped, this many times is given up.
    worker_max_failures: Annotated[PositiveInt, InFile("worker.job.max_failures")]
    # The wait before a failed job is tried again; it doubles with each failure.
    worker_retry_delay: Annotated[Duration, InFile("worker.job.retry_delay")]
    # How long a planned stop waits for the jobs being done before it gives them back.
    worker_shutdown_timeout: Annotated[Duration, InFile("worker.shutdown_timeout")]
