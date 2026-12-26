"""The route of the usage of the signed-in user."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query

from khoailanggraph.modules.usage.application.budget_setting import BudgetSetting  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.usage.application.usage_report import UsageReport  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.usage.infrastructure.dependencies import budget_setting, usage_report
from khoailanggraph.modules.usage.infrastructure.schemas import (
    BudgetBody,
    BudgetResponse,
    UsageGroupSchema,
    UsageResponse,
    UsageTotalsSchema,
)
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.usage.domain.cost.month_usage import MonthUsage
    from khoailanggraph.modules.usage.domain.cost.usage_totals import UsageTotals

# The usage of a user belongs to the account in the schema.
usage_router = APIRouter(tags=["account"])


@usage_router.get("/me/usage")
@raises(ErrorCode.INVALID_REQUEST)
async def get_usage(
    user: CurrentUser,
    report: Annotated[UsageReport, Depends(usage_report)],
    month: Annotated[str | None, Query()] = None,
    group_by: Annotated[str | None, Query()] = None,
) -> UsageResponse:
    """The tokens and the cost of the user in a calendar month, in total and by group."""
    return _usage_response(await report.of_month(user.id, month, group_by))


@usage_router.put("/me/budget")
async def put_budget(
    body: BudgetBody,
    user: CurrentUser,
    setting: Annotated[BudgetSetting, Depends(budget_setting)],
) -> BudgetResponse:
    """Set the budget of a month of the user, or remove it with null."""
    return BudgetResponse(budget_usd=await setting.set_month(user.id, body.budget_usd))


def _totals(usage: UsageTotals) -> UsageTotalsSchema:
    return UsageTotalsSchema(**asdict(usage))


def _usage_response(usage: MonthUsage) -> UsageResponse:
    return UsageResponse(
        month=usage.month,
        budget_usd=usage.budget_usd,
        total=_totals(usage.total),
        groups=[
            UsageGroupSchema(key=group.key, usage=_totals(group.usage)) for group in usage.groups
        ],
    )
