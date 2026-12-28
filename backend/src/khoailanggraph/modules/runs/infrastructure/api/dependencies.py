"""What the run routes take from their request, and the operations of the runs built for it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Protocol

from fastapi import Depends, Request

from khoailanggraph.modules.model_catalog.adapters import ServedModels  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs.application.run_access import RunAccess
from khoailanggraph.modules.runs.application.run_cancellation import RunCancellation
from khoailanggraph.modules.runs.application.run_config_resolution import RunPolicy
from khoailanggraph.modules.runs.application.run_resumption import RunResumption
from khoailanggraph.modules.runs.application.run_retry import RunRetry
from khoailanggraph.modules.runs.domain.run import Run
from khoailanggraph.modules.runs.infrastructure import config as run_config
from khoailanggraph.modules.runs.infrastructure.repositories.repositories import (
    SqlInterruptRepository,
    SqlRunRepository,
    SqlWaitingStepRepository,
)
from khoailanggraph.modules.runs.infrastructure.run_adapters import (
    PolicyRetrySettingsResolution,
    SqlThreadOfRun,
    UsageMonthlyBudget,
)
from khoailanggraph.modules.runs.infrastructure.run_settings import RunSettings
from khoailanggraph.modules.runs.infrastructure.stores.events import SqlRunEventsBesideWalk
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.usage.adapters import CurrentBudgetCheck  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http import (
    deps,
    rate_limit,
)
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_dependency, state_of
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import RunId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from uuid import UUID

    from fastapi import FastAPI

    from khoailanggraph.modules.runs.application.ports import KeptRunCalls, KeptRunStates
    from khoailanggraph.shared.database.session_types import AsyncSession


RUN_SETTINGS: AppKey[RunSettings] = AppKey("run_settings")
CurrentRunSettings = Annotated[RunSettings, Depends(state_dependency(RUN_SETTINGS))]


def run_policy(
    db: deps.DbSession,
    user: CurrentUser,
    settings: CurrentRunSettings,
    models: ServedModels,
    budget: CurrentBudgetCheck,
) -> RunPolicy:
    """The policy for the signed-in user, by the run settings, the models the app serves and the
    budget of their month."""
    return run_config.run_policy(db, user.id, settings, models, UsageMonthlyBudget(budget))


Policy = Annotated[RunPolicy, Depends(run_policy)]


# The start of the keys of the limit of the requests that start work of a model.
RUN_REQUEST_OF_USER = "run-request-user"


@raises(ErrorCode.RATE_LIMITED)
async def count_run_request(request: Request, user: CurrentUser) -> None:
    """Refuse a user who started work of a model, or let it go on, too often lately."""
    await rate_limit.count(
        request,
        RUN_REQUEST_OF_USER,
        str(user.id),
        rate_limit.limits_of(request).rate_limit_max_run_requests,
    )


# For the routes that start work of a model or let it go on.
RunRequestLimit = Depends(count_run_request)


class RunDispatcher(Protocol):
    """What starts the walk of a run once a request has written it."""

    async def commit_and_start(
        self, session: AsyncSession, run_id: RunId, resume_interrupt: UUID | None = None
    ) -> None:
        """Commit what the request wrote and start the walk of the run, from the answer to the
        interrupt `resume_interrupt` when there is one."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class RunPorts:
    """The ports of the runs that the composition root fills."""

    run_dispatcher: RunDispatcher
    kept_states: KeptRunStates
    kept_calls: KeptRunCalls


RUN_PORTS: AppKey[RunPorts] = AppKey("run_ports")


def run_dispatcher_of(app: FastAPI) -> RunDispatcher:
    """What starts the walk of the runs of the app."""
    return state_of(app, RUN_PORTS).run_dispatcher


def kept_states_of(app: FastAPI) -> KeptRunStates:
    """The states that the walks of the runs of the app kept."""
    return state_of(app, RUN_PORTS).kept_states


def kept_calls_of(app: FastAPI) -> KeptRunCalls:
    """The calls that the steps of the runs of the app kept."""
    return state_of(app, RUN_PORTS).kept_calls


def run_access(db: deps.DbSession) -> RunAccess:
    """The runs of the projects that a user may open."""
    return RunAccess(SqlRunRepository(db), can_open_project=projects_facade(db).is_open_to)


@raises(ErrorCode.NOT_FOUND)
async def owned_run(run_id: RunId, user: CurrentUser, db: deps.DbSession) -> Run:
    """The run of the path in a project of the signed-in user; any other id answers 404."""
    return await run_access(db).open_run(run_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def owned_run_row(run: Annotated[Run, Depends(owned_run)], db: deps.DbSession) -> RunRow:
    """The row of the run of the path in a project of the signed-in user; any other id answers
    404."""
    return await db.get_one(RunRow, run.id)


# A type for a route that reads the run or its row, a mark for one that only needs the check.
OwnedRun = Annotated[Run, Depends(owned_run)]
OwnedRunRow = Annotated[RunRow, Depends(owned_run_row)]
OwnsRun = Depends(owned_run)


def run_cancellation(request: Request, db: deps.DbSession) -> RunCancellation:
    """Stopping the runs, with the session of the request."""
    return RunCancellation(
        SqlRunRepository(db),
        SqlInterruptRepository(db),
        SqlWaitingStepRepository(db),
        thread=SqlThreadOfRun(db),
        events=SqlRunEventsBesideWalk(db),
        kept_calls=kept_calls_of(request.app),
        clock=utcnow,
    )


def run_retry(db: deps.DbSession, policy: Policy, budget: CurrentBudgetCheck) -> RunRetry:
    """Starting the runs again from a step, with the session of the request."""
    return RunRetry(
        SqlRunRepository(db),
        budget=UsageMonthlyBudget(budget),
        settings=PolicyRetrySettingsResolution(db, policy),
        new_id=new_id,
    )


def run_resumption(db: deps.DbSession, budget: CurrentBudgetCheck) -> RunResumption:
    """Answering the interrupts of the runs, with the session of the request."""
    return RunResumption(
        SqlRunRepository(db),
        SqlInterruptRepository(db),
        budget=UsageMonthlyBudget(budget),
        clock=utcnow,
        new_id=new_id,
    )
