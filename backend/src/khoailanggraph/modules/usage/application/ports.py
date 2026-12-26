"""What the usage needs from outside: a ledger of the costs, read and written in the transaction of
the caller, and the budgets that the users set."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from khoailanggraph.modules.usage.domain.cost_entry import CostEntry
    from khoailanggraph.shared.types.aggregate_ids import UserId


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


class SyncCostLedger(Protocol):
    """The ledger of the costs, for a caller that does not await; it never commits."""

    def record(self, entry: CostEntry) -> None:
        """Keep a cost."""
        ...

    def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the costs of the user from `start` up to `end` add up to, in US dollars."""
        ...


class BudgetLimits(Protocol):
    """The budgets that the users set for themselves."""

    async def monthly_budget_usd(self, user_id: UserId) -> float | None:
        """The budget of a month that the user set, in US dollars; None when they set none."""
        ...
