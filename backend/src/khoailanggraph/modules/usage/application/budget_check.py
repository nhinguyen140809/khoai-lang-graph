"""The budget of the month of a user against what they spent in it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.usage.domain import calendar_months, messages
from khoailanggraph.modules.usage.domain.budget.budget_period import BudgetPeriod
from khoailanggraph.modules.usage.domain.budget.budget_status import BudgetStatus
from khoailanggraph.modules.usage.domain.budget.effective_budget import effective_budget_usd
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.usage.application.ports import BudgetRepository, CostLedger
    from khoailanggraph.shared.time.clock import Clock
    from khoailanggraph.shared.types.user_id import UserId


class BudgetCheck:
    """What a user spent in the current calendar month in UTC, and whether their budget has some
    left. A user who set no budget has the default; no default means no limit."""

    def __init__(
        self,
        ledger: CostLedger,
        budgets: BudgetRepository,
        *,
        default_budget_usd: float | None,
        clock: Clock,
    ) -> None:
        self._ledger = ledger
        self._budgets = budgets
        self._default_budget_usd = default_budget_usd
        self._clock = clock

    async def budget_of(self, user_id: UserId) -> float | None:
        """The budget of a month of the user, in US dollars; None when it has no limit."""
        own = await self._budgets.limit_usd_of(user_id, BudgetPeriod.MONTH)
        return effective_budget_usd(own, self._default_budget_usd)

    async def status_of(self, user_id: UserId) -> BudgetStatus:
        """How the budget of the user stands in the current month."""
        start, end = calendar_months.month_of(self._clock())
        return BudgetStatus(
            budget_usd=await self.budget_of(user_id),
            spent_usd=await self._ledger.spent_usd_of_user_in(user_id, start, end),
        )

    async def ensure_left(self, user_id: UserId) -> None:
        """Answer `budget_exceeded` when the month of the user has no budget left. The spend is
        read only when the user has a budget."""
        if await self.budget_of(user_id) is None:
            return
        if (await self.status_of(user_id)).is_spent():
            raise AppError(ErrorCode.BUDGET_EXCEEDED, messages.BUDGET_SPENT)
