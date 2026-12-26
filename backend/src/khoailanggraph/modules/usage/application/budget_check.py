"""The budget of the month of a user against what they spent in it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.usage.domain import calendar_months, messages
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.usage.application.ports import BudgetLimits, CostReads
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.clock import Clock


class BudgetCheck:
    """What a user spent in the current calendar month in UTC, and whether their budget has some
    left. A user who set no budget has the default; no default means no limit."""

    def __init__(
        self,
        costs: Sequence[CostReads],
        limits: BudgetLimits,
        *,
        default_budget_usd: float | None,
        clock: Clock,
    ) -> None:
        self._costs = costs
        self._limits = limits
        self._default_budget_usd = default_budget_usd
        self._clock = clock

    async def budget_of(self, user_id: UserId) -> float | None:
        """The budget of a month of the user, in US dollars; None when it has no limit."""
        own = await self._limits.monthly_budget_usd(user_id)
        return own if own is not None else self._default_budget_usd

    async def spent_this_month(self, user_id: UserId) -> float:
        """What the user spent in the current month, in US dollars."""
        start, end = calendar_months.month_of(self._clock())
        spent = 0.0
        for source in self._costs:
            spent += await source.spent_usd_of_user_in(user_id, start, end)
        return spent

    async def ensure_left(self, user_id: UserId) -> None:
        """Answer `budget_exceeded` when the month of the user has no budget left."""
        budget = await self.budget_of(user_id)
        if budget is not None and await self.spent_this_month(user_id) >= budget:
            raise AppError(ErrorCode.BUDGET_EXCEEDED, messages.BUDGET_SPENT)
