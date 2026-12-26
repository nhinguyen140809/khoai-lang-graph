"""The periods that a budget limits the spend of."""

from __future__ import annotations

from enum import StrEnum


class BudgetPeriod(StrEnum):
    """The period of a budget: the calendar month in UTC."""

    MONTH = "month"
