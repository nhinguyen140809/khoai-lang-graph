"""The runs feature (models registered via api.models_registry)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs.job_dependencies import ReplyJobDependencies, RunJobDependencies
from khoailanggraph.features.runs.job_kinds import REPLY_JOB, RUN_JOB
from khoailanggraph.platform.app_state import AppKey

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Callable, Mapping
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.runs.background import RunDispatcher
    from khoailanggraph.features.runs.change_sets import LatestWorkflowDocuments
    from khoailanggraph.features.runs.executor import RunExecutor
    from khoailanggraph.features.runs.project_activity import (
        SqlRunOverview,
        SqlUnfinishedRuns,
    )
    from khoailanggraph.features.runs.sql_project_runs import SqlProjectRuns
    from khoailanggraph.features.runs.thread_activity import (
        SqlThreadRunOverview,
        SqlUnfinishedThreadRuns,
    )
    from khoailanggraph.platform.jobs import JobHandler, JobKind
    from khoailanggraph.settings import DatabaseSettings, RunExecution

__all__ = [
    "REPLY_JOB",
    "RUN_DISPATCHER",
    "RUN_JOB",
    "ReplyJobDependencies",
    "RunJobDependencies",
    "job_handlers",
    "latest_workflow_documents",
    "project_runs",
    "recover_runs",
    "run_dispatcher",
    "run_executor",
    "run_overview",
    "thread_run_overview",
    "unfinished_runs",
    "unfinished_thread_runs",
]

# What starts the runs and the replies of an API process, with what the process opened.
RUN_DISPATCHER: AppKey[RunDispatcher] = AppKey("run_dispatcher")

# The functions below load what they need when they are called: the features that the walk of a run
# writes with import the models of this one, and would find it half loaded.


def job_handlers(
    engine: Engine,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    database: DatabaseSettings,
) -> Mapping[JobKind, JobHandler]:
    """What does each kind of job, for a worker; a reply opens its own engine on `database`."""
    from khoailanggraph.features.runs.jobs import RunJobHandler  # noqa: PLC0415
    from khoailanggraph.features.runs.reply_jobs import ReplyJobHandler  # noqa: PLC0415

    return {
        RUN_JOB: RunJobHandler(engine, run_job_dependencies),
        REPLY_JOB: ReplyJobHandler(reply_job_dependencies, database),
    }


def recover_runs(engine: Engine) -> list[UUID]:
    """See `recovery.recover_runs`."""
    from khoailanggraph.features.runs import recovery  # noqa: PLC0415

    return recovery.recover_runs(engine)


def run_executor(run_execution: RunExecution) -> RunExecutor:
    """What walks the runs of an API process, in the way the settings name."""
    from khoailanggraph.features.runs.executor import RunExecutor  # noqa: PLC0415

    return RunExecutor(run_execution)


def run_dispatcher(  # noqa: PLR0913 - one argument per dependency of the dispatcher
    *,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    engine: Engine,
    open_session: Callable[[], AsyncSession],
    executor: RunExecutor,
    reply_tasks: set[asyncio.Task[None]],
) -> RunDispatcher:
    """What starts the runs and the replies of an API process."""
    from khoailanggraph.features.runs.background import RunDispatcher  # noqa: PLC0415

    return RunDispatcher(
        run_job_dependencies, reply_job_dependencies, engine, open_session, executor, reply_tasks
    )


def run_overview(db: AsyncSession) -> SqlRunOverview:
    """The runs of the projects, as a list of projects shows them, read with the session `db`."""
    from khoailanggraph.features.runs.project_activity import SqlRunOverview  # noqa: PLC0415

    return SqlRunOverview(db)


def unfinished_runs(db: AsyncSession) -> SqlUnfinishedRuns:
    """Whether a project has a run that is not finished, read with the session `db`."""
    from khoailanggraph.features.runs.project_activity import SqlUnfinishedRuns  # noqa: PLC0415

    return SqlUnfinishedRuns(db)


def latest_workflow_documents() -> LatestWorkflowDocuments:
    """What the version of the definition that a new run uses says of its documents."""
    from khoailanggraph.features.runs.change_sets import LatestWorkflowDocuments  # noqa: PLC0415

    return LatestWorkflowDocuments()


def project_runs(db: AsyncSession) -> SqlProjectRuns:
    """The runs of a project, as a restore asks of them, read with the session `db`."""
    from khoailanggraph.features.runs.sql_project_runs import SqlProjectRuns  # noqa: PLC0415

    return SqlProjectRuns(db)


def thread_run_overview(db: AsyncSession) -> SqlThreadRunOverview:
    """The runs of the threads, as a list of threads shows them, read with the session `db`."""
    from khoailanggraph.features.runs.thread_activity import SqlThreadRunOverview  # noqa: PLC0415

    return SqlThreadRunOverview(db)


def unfinished_thread_runs(db: AsyncSession) -> SqlUnfinishedThreadRuns:
    """Whether a thread has a run that is not finished, read with the session `db`."""
    from khoailanggraph.features.runs.thread_activity import (  # noqa: PLC0415
        SqlUnfinishedThreadRuns,
    )

    return SqlUnfinishedThreadRuns(db)
