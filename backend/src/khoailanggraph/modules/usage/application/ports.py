"""What the usage needs from the modules that keep the uses of models and the budgets of the
users: each source of costs and the budgets are read through these ports."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from khoailanggraph.modules.usage.domain.cost_record import CostRecord
    from khoailanggraph.shared.types.aggregate_ids import UserId


class CostReads(Protocol):
    """The uses of models of one kind that the users paid for, read from where they are kept.
    Each source decides which of its uses fall in a period."""

    async def records_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostRecord]:
        """Each use of the user that falls in the period from `start` up to `end`."""
        ...

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the uses of the user that a budget counts in the period cost, in US dollars."""
        ...


class BudgetLimits(Protocol):
    """The budgets that the users set for themselves."""

    async def monthly_budget_usd(self, user_id: UserId) -> float | None:
        """The budget of a month that the user set, in US dollars; None when they set none."""
        ...
