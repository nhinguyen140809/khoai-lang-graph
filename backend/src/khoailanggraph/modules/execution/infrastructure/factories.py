"""What the composition roots of a process build the execution with: the handlers of the jobs of
a worker, the recovery of the runs that a stopped process left, and what walks the runs of an API
process and starts its replies."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.job_kinds import (
    REPLY_JOB,
    RUN_JOB,
    THREAD_SUMMARY_JOB,
)
from khoailanggraph.shared.http.state.app_state import AppKey

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Callable, Mapping

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.execution.infrastructure.background import (
        BackgroundRunDispatcher,
    )
    from khoailanggraph.modules.execution.infrastructure.executor import RunExecutor
    from khoailanggraph.modules.execution.infrastructure.in_process_jobs import InProcessJobs
    from khoailanggraph.modules.execution.infrastructure.recording.change_sets import (
        LatestWorkflowDocuments,
    )
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        ReplyJobDependencies,
        RunJobDependencies,
    )
    from khoailanggraph.modules.runs.adapters import RunExecutionMode
    from khoailanggraph.shared.jobs import JobHandler, JobKind
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.settings import DatabaseSettings
    from khoailanggraph.shared.settings.worker import WorkerSettings

# What starts the runs and the replies of an API process, with what the process opened.
RUN_DISPATCHER: AppKey[BackgroundRunDispatcher] = AppKey("run_dispatcher")

# The functions below load what they need when they are called: the features that the walk of a run
# writes with import the models of this one, and would find it half loaded.


def job_handlers(
    engine: Engine,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    database: DatabaseSettings,
) -> Mapping[JobKind, JobHandler]:
    """What does each kind of job, for a worker; a reply opens its own engine on `database`."""
    from khoailanggraph.modules.execution.infrastructure.replies.reply_jobs import ReplyJobHandler  # noqa: PLC0415
    from khoailanggraph.modules.execution.infrastructure.replies.thread_summaries import (  # noqa: PLC0415
        ThreadSummaryJobHandler,
    )
    from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import RunJobHandler  # noqa: PLC0415

    return {
        RUN_JOB: RunJobHandler(engine, run_job_dependencies),
        REPLY_JOB: ReplyJobHandler(reply_job_dependencies, database),
        THREAD_SUMMARY_JOB: ThreadSummaryJobHandler(engine, reply_job_dependencies.model_clients),
    }


def recover_runs(engine: Engine) -> list[RunId]:
    """See `run_recovery.recover_runs`."""
    from khoailanggraph.modules.execution.infrastructure import run_recovery  # noqa: PLC0415

    return run_recovery.recover_runs(engine)


def run_executor(run_execution: RunExecutionMode) -> RunExecutor:
    """What walks the runs of an API process, in the way the settings name."""
    from khoailanggraph.modules.execution.infrastructure.executor import RunExecutor  # noqa: PLC0415

    return RunExecutor(run_execution)


def in_process_jobs(
    engine: Engine,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    database: DatabaseSettings,
    settings: WorkerSettings,
) -> InProcessJobs:
    """The runs and the replies that an API process does itself, as jobs that it owns, within the
    limits of a worker."""
    from khoailanggraph.modules.execution.infrastructure.in_process_jobs import InProcessJobs  # noqa: PLC0415
    from khoailanggraph.shared.jobs import SqlJobQueue, WorkerLimits  # noqa: PLC0415

    concurrency = {
        RUN_JOB: settings.worker_max_runs,
        REPLY_JOB: settings.worker_max_assistant_turns,
    }
    return InProcessJobs(
        queue=SqlJobQueue(engine),
        engine=engine,
        run_dependencies=run_job_dependencies,
        reply_dependencies=reply_job_dependencies,
        database=database,
        limits=WorkerLimits.of(settings, concurrency),
    )


def run_dispatcher(  # noqa: PLR0913 - one argument per dependency of the dispatcher
    *,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    engine: Engine,
    open_session: Callable[[], AsyncSession],
    executor: RunExecutor,
    in_process: InProcessJobs,
    reply_tasks: set[asyncio.Task[None]],
) -> BackgroundRunDispatcher:
    """What starts the runs and the replies of an API process."""
    from khoailanggraph.modules.execution.infrastructure.background import (  # noqa: PLC0415
        BackgroundRunDispatcher,
    )

    return BackgroundRunDispatcher(
        run_job_dependencies,
        reply_job_dependencies,
        engine,
        open_session,
        executor,
        in_process,
        reply_tasks,
    )


def latest_workflow_documents() -> LatestWorkflowDocuments:
    """What the version of the definition that a new run uses says of its documents."""
    from khoailanggraph.modules.execution.infrastructure.recording.change_sets import (  # noqa: PLC0415
        LatestWorkflowDocuments,
    )

    return LatestWorkflowDocuments()
