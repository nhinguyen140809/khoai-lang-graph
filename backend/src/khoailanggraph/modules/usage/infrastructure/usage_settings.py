"""The settings of the usage."""

from __future__ import annotations

from typing import Annotated

from khoailanggraph.shared.settings import EnvSettings, InFile


class UsageSettings(EnvSettings):
    """The budget that holds for a user who set none."""

    # The budget of a user per calendar month in UTC (US dollars) when the user has none of
    # their own; None means no limit.
    default_monthly_budget_usd: Annotated[float | None, InFile("usage.default_monthly_budget_usd")]
