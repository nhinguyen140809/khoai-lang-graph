"""The usage of a user in one calendar month, against the budget of the month."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.usage.domain.cost.usage_totals import UsageTotals


@dataclass(frozen=True, slots=True, kw_only=True)
class GroupUsage:
    """The usage of one day, project, agent role or model of the month."""

    key: str
    usage: UsageTotals


@dataclass(frozen=True, slots=True, kw_only=True)
class MonthUsage:
    """The usage of a user in a month written as `YYYY-MM`: the total, the groups when it was
    grouped, and the budget of the month, None when it has no limit."""

    month: str
    budget_usd: float | None
    total: UsageTotals
    groups: tuple[GroupUsage, ...]
