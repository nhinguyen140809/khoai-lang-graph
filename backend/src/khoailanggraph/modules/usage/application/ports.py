"""What the usage keeps: a ledger of the costs and the budgets that the users set, each read and
written in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.usage.domain.budget.budget_period import BudgetPeriod
    from khoailanggraph.modules.usage.domain.cost.cost_entry import CostEntry
    from khoailanggraph.modules.usage.domain.cost.usage_totals import UsageTotals
    from khoailanggraph.shared.types.user_id import UserId


class CostLedger(Protocol):
    """The costs of the users, kept once each and never changed; it never commits."""

    async def record(self, entry: CostEntry) -> None:
        """Keep a cost."""
        ...

    async def entries_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostEntry]:
        """Each cost of the user that occurred from `start` up to `end`."""
        ...

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the costs of the user from `start` up to `end` add up to, in US dollars."""
        ...

    async def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        """What the costs of each source add up to; a source with no cost is left out."""
        ...


class SyncCostLedger(Protocol):
    """The ledger of the costs, for a caller that does not await; it never commits."""

    def record(self, entry: CostEntry) -> None:
        """Keep a cost."""
        ...

    def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the costs of the user from `start` up to `end` add up to, in US dollars."""
        ...

    def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        """What the costs of each source add up to; a source with no cost is left out."""
        ...


class BudgetRepository(Protocol):
    """The budgets that the users set for themselves; it never commits."""

    async def limit_usd_of(self, user_id: UserId, period: BudgetPeriod) -> float | None:
        """The budget that the user set for the period, in US dollars; None when they set none."""
        ...

    async def set_limit_usd(
        self, user_id: UserId, period: BudgetPeriod, limit_usd: float | None
    ) -> None:
        """Set the budget of the user for the period; None removes it."""
        ...


class SyncBudgetRepository(Protocol):
    """The budgets that the users set, for a caller that does not await; it never commits."""

    def limit_usd_of(self, user_id: UserId, period: BudgetPeriod) -> float | None:
        """The budget that the user set for the period, in US dollars; None when they set none."""
        ...
