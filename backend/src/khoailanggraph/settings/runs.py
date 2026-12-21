"""How runs execute and what they may spend."""

from __future__ import annotations

from enum import StrEnum

from khoailanggraph.settings.env import EnvSettings


class RunExecution(StrEnum):
    """Where a run walks its workflow."""

    # On a thread of the API process; the request answers at once.
    BACKGROUND = "background"
    # Inside the request, for tests and scripts that need the finished run in the response.
    INLINE = "inline"


class RunSettings(EnvSettings):
    """The execution, the default reviews, the budget and the time limits of runs."""

    run_execution: RunExecution = RunExecution.BACKGROUND
    # The reviews a run pauses for when neither the request, the project nor the user settings
    # name any: None pauses at every checkpoint of the workflow, an empty list at none.
    default_review_checkpoints: list[str] | None = None
    # The budget of a user per calendar month in UTC (US dollars) when the user has none of
    # their own; None means no limit.
    default_monthly_budget_usd: float | None = 20.0
    # Time limits (seconds): a node may work this long before its next call to a model is
    # refused (error code `timeout`), and a tool call (search, documents) this long.
    node_timeout_seconds: float = 900.0
    tool_timeout_seconds: float = 60.0
