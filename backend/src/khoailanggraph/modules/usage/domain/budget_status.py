"""How a budget of a user stands in its period."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class BudgetStatus:
    """What a user spent in the current period, in US dollars, against their budget; a budget of
    None has no limit."""

    budget_usd: float | None
    spent_usd: float

    @property
    def left_usd(self) -> float | None:
        """What the user may still spend; None when the budget has no limit."""
        return None if self.budget_usd is None else max(self.budget_usd - self.spent_usd, 0.0)

    def is_spent(self) -> bool:
        """Whether the budget has nothing left."""
        return self.budget_usd is not None and self.spent_usd >= self.budget_usd
