"""What the routes and the other modules take from a request about the usage: the sources of
costs and the budgets that the composition root fills, read over the session of the request."""

from __future__ import annotations

from collections.abc import Callable  # noqa: TC003 - the dataclass reads its annotations at run time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002 - the dataclass reads its annotations at run time

from khoailanggraph.modules.usage.application.budget_check import BudgetCheck
from khoailanggraph.modules.usage.application.ports import (  # noqa: TC001 - the dataclass reads its annotations at run time
    BudgetLimits,
    CostReads,
)
from khoailanggraph.modules.usage.application.usage_report import UsageReport
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.app_state import AppKey, state_of
from khoailanggraph.shared.system_clock import utcnow


@dataclass(frozen=True, slots=True, kw_only=True)
class UsagePorts:
    """The ports of the usage that the composition root fills, each built over the database
    session of a request: the sources of costs, in the order that a report adds them, and the
    budgets that the users set."""

    cost_reads: tuple[Callable[[AsyncSession], CostReads], ...]
    budget_limits: Callable[[AsyncSession], BudgetLimits]


USAGE_PORTS: AppKey[UsagePorts] = AppKey("usage_ports")


def budget_check(
    request: Request, db: deps.DbSession, settings: deps.CurrentSettings
) -> BudgetCheck:
    """The budget of the month of a user, read with the session of the request."""
    ports = state_of(request.app, USAGE_PORTS)
    return BudgetCheck(
        tuple(read(db) for read in ports.cost_reads),
        ports.budget_limits(db),
        default_budget_usd=settings.runs.default_monthly_budget_usd,
        clock=utcnow,
    )


CurrentBudgetCheck = Annotated[BudgetCheck, Depends(budget_check)]


def usage_report(request: Request, db: deps.DbSession, budget: CurrentBudgetCheck) -> UsageReport:
    """The usage of the months of a user, read with the session of the request."""
    ports = state_of(request.app, USAGE_PORTS)
    return UsageReport(tuple(read(db) for read in ports.cost_reads), budget, clock=utcnow)
