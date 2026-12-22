"""The runs feature (models registered via api.models_registry)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs.job_dependencies import ReplyJobDependencies, RunJobDependencies
from khoailanggraph.features.runs.job_kinds import ASSISTANT_TURN_JOB, RUN_JOB
from khoailanggraph.platform.app_state import AppKey

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Callable, Mapping
    from uuid import UUID

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.runs.background import RunDispatcher
    from khoailanggraph.features.runs.executor import RunExecutor
    from khoailanggraph.platform.jobs import JobHandler, JobKind
    from khoailanggraph.settings import DatabaseSettings, RunExecution

__all__ = [
    "ASSISTANT_TURN_JOB",
    "RUN_DISPATCHER",
    "RUN_JOB",
    "ReplyJobDependencies",
    "RunJobDependencies",
    "job_handlers",
    "recover_runs",
    "run_dispatcher",
    "run_executor",
]

# What starts the runs and the answers of an API process, with what the process opened.
RUN_DISPATCHER: AppKey[RunDispatcher] = AppKey("run_dispatcher")

# The functions below load what they need when they are called: the features that the walk of a run
# writes with import the models of this one, and would find it half loaded.


def job_handlers(
    engine: Engine,
    run_job_dependencies: RunJobDependencies,
    reply_job_dependencies: ReplyJobDependencies,
    database: DatabaseSettings,
) -> Mapping[JobKind, JobHandler]:
    """What does each kind of job, for a worker; an answer opens its own engine on `database`."""
    from khoailanggraph.features.runs.assistant_turn_jobs import AssistantTurnJobHandler  # noqa: PLC0415
    from khoailanggraph.features.runs.jobs import RunJobHandler  # noqa: PLC0415

    return {
        RUN_JOB: RunJobHandler(engine, run_job_dependencies),
        ASSISTANT_TURN_JOB: AssistantTurnJobHandler(reply_job_dependencies, database),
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
    answers: set[asyncio.Task[None]],
) -> RunDispatcher:
    """What starts the runs and the answers of an API process."""
    from khoailanggraph.features.runs.background import RunDispatcher  # noqa: PLC0415

    return RunDispatcher(
        run_job_dependencies, reply_job_dependencies, engine, open_session, executor, answers
    )
