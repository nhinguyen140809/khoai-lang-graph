"""Which budget applies to a month of a user."""

from __future__ import annotations


def effective_budget_usd(own_usd: float | None, default_usd: float | None) -> float | None:
    """The budget of a month in US dollars: the one the user set, else the default of the server;
    None when neither is set, which means no limit."""
    return own_usd if own_usd is not None else default_usd
