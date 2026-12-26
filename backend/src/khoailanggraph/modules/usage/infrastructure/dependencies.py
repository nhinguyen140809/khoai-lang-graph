"""What the routes and the other modules take from a request about the usage, read over the
session of the request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from khoailanggraph.modules.usage.application.budget_check import BudgetCheck
from khoailanggraph.modules.usage.application.budget_setting import BudgetSetting
from khoailanggraph.modules.usage.application.usage_report import UsageReport
from khoailanggraph.modules.usage.infrastructure.budgets import budget_repository
from khoailanggraph.modules.usage.infrastructure.ledger import cost_ledger
from khoailanggraph.modules.usage.infrastructure.usage_settings import UsageSettings
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_dependency
from khoailanggraph.shared.time.system_clock import utcnow

USAGE_SETTINGS: AppKey[UsageSettings] = AppKey("usage_settings")
CurrentUsageSettings = Annotated[UsageSettings, Depends(state_dependency(USAGE_SETTINGS))]


def budget_check(db: deps.DbSession, settings: CurrentUsageSettings) -> BudgetCheck:
    """The budget of the month of a user, read with the session of the request."""
    return BudgetCheck(
        cost_ledger(db),
        budget_repository(db),
        default_budget_usd=settings.default_monthly_budget_usd,
        clock=utcnow,
    )


CurrentBudgetCheck = Annotated[BudgetCheck, Depends(budget_check)]


def usage_report(db: deps.DbSession, budget: CurrentBudgetCheck) -> UsageReport:
    """The usage of the months of a user, read with the session of the request."""
    return UsageReport(cost_ledger(db), budget, clock=utcnow)


def budget_setting(db: deps.DbSession, budget: CurrentBudgetCheck) -> BudgetSetting:
    """The setting of the budget of a user, over the session of the request."""
    return BudgetSetting(budget_repository(db), budget)
