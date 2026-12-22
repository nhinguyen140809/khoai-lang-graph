"""The runs feature (models registered via api.models_registry)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs.job_kinds import ASSISTANT_TURN_JOB, RUN_JOB

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from sqlalchemy import Engine

    from khoailanggraph.features.runs.executor import RunExecutor
    from khoailanggraph.platform.jobs import JobHandler, JobKind
    from khoailanggraph.settings import RunExecution, Settings

__all__ = [
    "ASSISTANT_TURN_JOB",
    "RUN_JOB",
    "job_handlers",
    "recover_runs",
    "run_executor",
]

# The functions below load what they need when they are called: the features that the walk of a run
# writes with import the models of this one, and would find it half loaded.


def job_handlers(engine: Engine, settings: Settings) -> Mapping[JobKind, JobHandler]:
    """What does each kind of job, for a worker."""
    from khoailanggraph.features.runs.assistant_turn_jobs import AssistantTurnJobHandler  # noqa: PLC0415
    from khoailanggraph.features.runs.jobs import RunJobHandler  # noqa: PLC0415

    return {
        RUN_JOB: RunJobHandler(engine, settings),
        ASSISTANT_TURN_JOB: AssistantTurnJobHandler(settings),
    }


def recover_runs(engine: Engine) -> list[UUID]:
    """See `recovery.recover_runs`."""
    from khoailanggraph.features.runs import recovery  # noqa: PLC0415

    return recovery.recover_runs(engine)


def run_executor(run_execution: RunExecution) -> RunExecutor:
    """What walks the runs of an API process, in the way the settings name."""
    from khoailanggraph.features.runs.executor import RunExecutor  # noqa: PLC0415

    return RunExecutor(run_execution)
