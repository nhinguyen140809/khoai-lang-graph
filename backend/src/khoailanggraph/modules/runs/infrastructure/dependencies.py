"""What the run routes take from their request, and the operations of the runs built for it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Protocol

from fastapi import Depends, Request

from khoailanggraph.modules.model_catalog import ServedModels  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.modules.runs.application.run_access import RunAccess
from khoailanggraph.modules.runs.application.run_cancellation import RunCancellation
from khoailanggraph.modules.runs.application.run_resumption import RunResumption
from khoailanggraph.modules.runs.application.run_retry import RunRetry
from khoailanggraph.modules.runs.domain.run import Run
from khoailanggraph.modules.runs.infrastructure.config import RunPolicy
from khoailanggraph.modules.runs.infrastructure.repositories import (
    SqlInterruptRepository,
    SqlRunRepository,
)
from khoailanggraph.modules.runs.infrastructure.run_adapters import (
    PolicyRetrySettingsResolution,
    SettingsMonthlyBudget,
    SqlThreadOfRun,
)
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.shared.http import (
    deps,
    rate_limit,
)
from khoailanggraph.shared.http.app_state import AppKey, state_of
from khoailanggraph.shared.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.guard_errors import raises
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import RunId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from uuid import UUID

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession


def run_policy(
    db: deps.DbSession,
    user: CurrentUser,
    settings: deps.CurrentSettings,
    models: ServedModels,
) -> RunPolicy:
    """The policy for the signed-in user, by the run settings and the models the app serves."""
    return RunPolicy(db, user.id, settings.runs, models)


Policy = Annotated[RunPolicy, Depends(run_policy)]


@raises(ErrorCode.RATE_LIMITED)
async def count_run_request(request: Request, user: CurrentUser) -> None:
    """Refuse a user who started work of a model, or let it go on, too often lately."""
    await rate_limit.count_run_request(request, user.id)


# For the routes that start work of a model or let it go on.
RunRequestLimit = Depends(count_run_request)


class RunStarts(Protocol):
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

    run_starts: RunStarts


RUN_PORTS: AppKey[RunPorts] = AppKey("run_ports")


def run_starts(app: FastAPI) -> RunStarts:
    """What starts the walk of the runs of the app."""
    return state_of(app, RUN_PORTS).run_starts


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


def run_cancellation(db: deps.DbSession) -> RunCancellation:
    """Stopping the runs, with the session of the request."""
    return RunCancellation(
        SqlRunRepository(db),
        SqlInterruptRepository(db),
        thread=SqlThreadOfRun(db),
        clock=utcnow,
    )


def run_retry(db: deps.DbSession, policy: Policy, settings: deps.CurrentSettings) -> RunRetry:
    """Starting the runs again from a step, with the session of the request."""
    return RunRetry(
        SqlRunRepository(db),
        budget=SettingsMonthlyBudget(db, settings.runs),
        settings=PolicyRetrySettingsResolution(db, policy),
        new_id=new_id,
    )


def run_resumption(db: deps.DbSession, settings: deps.CurrentSettings) -> RunResumption:
    """Answering the interrupts of the runs, with the session of the request."""
    return RunResumption(
        SqlRunRepository(db),
        SqlInterruptRepository(db),
        budget=SettingsMonthlyBudget(db, settings.runs),
        clock=utcnow,
        new_id=new_id,
    )


def default_monthly_budget(settings: deps.CurrentSettings) -> float | None:
    """The budget (US dollars) of a user who has none of their own."""
    return settings.runs.default_monthly_budget_usd


DefaultMonthlyBudget = Annotated[float | None, Depends(default_monthly_budget)]
