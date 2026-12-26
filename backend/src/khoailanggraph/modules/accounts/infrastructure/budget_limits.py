"""The budgets that the users set, as the usage reads them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.infrastructure.facade import accounts_facade
from khoailanggraph.modules.usage import BudgetLimits

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import UserId


class AccountBudgetLimits(BudgetLimits):
    """The budget of a month that each user set on their account."""

    def __init__(self, db: AsyncSession) -> None:
        self._accounts = accounts_facade(db)

    async def monthly_budget_usd(self, user_id: UserId) -> float | None:
        """See the port."""
        return await self._accounts.monthly_budget_usd(user_id)
