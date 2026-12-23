"""What the run routes take from their request."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from fastapi import Depends, Request

from khoailanggraph.features import model_catalog  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.runs import RUN_DISPATCHER, service
from khoailanggraph.features.runs.config import RunPolicy
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.platform.app_state import state_of
from khoailanggraph.platform.http import (
    deps,
    rate_limit,
)
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from fastapi import FastAPI

    from khoailanggraph.features.runs.background import RunDispatcher


def run_policy(
    db: deps.DbSession,
    user: CurrentUser,
    settings: deps.CurrentSettings,
    models: model_catalog.ServedModels,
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


def run_dispatcher(app: FastAPI) -> RunDispatcher:
    """What starts the runs and the replies of the app."""
    return state_of(app, RUN_DISPATCHER)


@raises(ErrorCode.NOT_FOUND)
async def owned_run(run_id: UUID, user: CurrentUser, db: deps.DbSession) -> RunRow:
    """The run of the path in a project of the signed-in user; any other id answers 404."""
    return await service.get_run_row(db, run_id, UUID(str(user.id)))


# A type for a route that reads the row, a mark for one that only needs the check.
OwnedRun = Annotated[RunRow, Depends(owned_run)]
OwnsRun = Depends(owned_run)


def default_monthly_budget(settings: deps.CurrentSettings) -> float | None:
    """The budget (US dollars) of a user who has none of their own."""
    return settings.runs.default_monthly_budget_usd


DefaultMonthlyBudget = Annotated[float | None, Depends(default_monthly_budget)]
