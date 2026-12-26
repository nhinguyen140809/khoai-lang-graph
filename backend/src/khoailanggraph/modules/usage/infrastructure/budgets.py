"""The budgets of the users in the database, for callers that await and for those that do not."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.usage.application.ports import BudgetRepository, SyncBudgetRepository
from khoailanggraph.modules.usage.infrastructure.tables import BudgetRow

if TYPE_CHECKING:
    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.usage.domain.budget.budget_period import BudgetPeriod
    from khoailanggraph.shared.types.user_id import UserId


class SqlBudgetRepository(BudgetRepository):
    """The budgets, read with a session that awaits."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def limit_usd_of(self, user_id: UserId, period: BudgetPeriod) -> float | None:
        """See the port."""
        return await self._db.scalar(_limit_statement(user_id, period))

    async def set_limit_usd(
        self, user_id: UserId, period: BudgetPeriod, limit_usd: float | None
    ) -> None:
        """See the port."""
        row = await self._db.scalar(
            select(BudgetRow).where(BudgetRow.user_id == user_id, BudgetRow.period == period)
        )
        if limit_usd is None:
            if row is not None:
                await self._db.delete(row)
        elif row is None:
            self._db.add(BudgetRow(user_id=user_id, period=period, limit_usd=limit_usd))
        else:
            row.limit_usd = limit_usd
        await self._db.flush()


class SyncSqlBudgetRepository(SyncBudgetRepository):
    """The budgets, read with a session that does not await."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def limit_usd_of(self, user_id: UserId, period: BudgetPeriod) -> float | None:
        """See the port."""
        return self._session.scalar(_limit_statement(user_id, period))


def budget_repository(db: AsyncSession) -> BudgetRepository:
    """The budgets over the session of the caller."""
    return SqlBudgetRepository(db)


def sync_budget_repository(session: Session) -> SyncBudgetRepository:
    """The budgets over the session of a caller that does not await."""
    return SyncSqlBudgetRepository(session)


def _limit_statement(user_id: UserId, period: BudgetPeriod) -> Select[float]:
    return select(BudgetRow.limit_usd).where(
        BudgetRow.user_id == user_id, BudgetRow.period == period
    )
