"""The budget of a month that a user sets for themselves."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.usage.domain import messages
from khoailanggraph.modules.usage.domain.budget.budget_period import BudgetPeriod
from khoailanggraph.shared.types.errors import field_invalid

if TYPE_CHECKING:
    from khoailanggraph.modules.usage.application.budget_check import BudgetCheck
    from khoailanggraph.modules.usage.application.ports import BudgetRepository
    from khoailanggraph.shared.types.user_id import UserId


class BudgetSetting:
    """Sets or removes the budget of a month of a user."""

    def __init__(self, budgets: BudgetRepository, check: BudgetCheck) -> None:
        self._budgets = budgets
        self._check = check

    async def set_month(self, user_id: UserId, budget_usd: float | None) -> float | None:
        """Set the budget of the month, or remove it with None so that the default applies.
        Returns the budget that applies afterwards."""
        if budget_usd is not None and budget_usd < 0:
            raise field_invalid(field="budget_usd", message=messages.BUDGET_NEGATIVE)
        await self._budgets.set_limit_usd(user_id, BudgetPeriod.MONTH, budget_usd)
        return await self._check.budget_of(user_id)
