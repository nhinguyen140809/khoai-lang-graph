"""How runs execute and what they may spend."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.duration import Duration
from khoailanggraph.shared.settings.env import EnvSettings


class RunExecutionMode(StrEnum):
    """Where a run walks its workflow."""

    # On a thread of the API process; the request answers at once.
    BACKGROUND = "background"
    # Inside the request, for tests and scripts that need the finished run in the response.
    INLINE = "inline"
    # In a worker, which is a process of its own; the request answers at once.
    WORKER = "worker"


class RunSettings(EnvSettings):
    """The execution, the default reviews, the budget and the time limits of runs."""

    run_execution: RunExecutionMode = RunExecutionMode.BACKGROUND
    # The reviews a run pauses for when neither the request, the project nor the user settings
    # name any: None pauses at every checkpoint of the workflow, an empty list at none.
    default_review_checkpoints: Annotated[
        list[str] | None, InFile("runs.defaults.review_checkpoints")
    ]
    # The budget of a user per calendar month in UTC (US dollars) when the user has none of
    # their own; None means no limit.
    default_monthly_budget_usd: Annotated[float | None, InFile("runs.defaults.monthly_budget_usd")]
    # Time limits: a node may work this long before its next call to a model is
    # refused (error code `timeout`), and a tool call (search, documents) this long.
    step_timeout: Annotated[Duration, InFile("runs.step_timeout")]
    tool_timeout: Annotated[Duration, InFile("runs.tool_timeout")]
    # The earlier messages of a thread that a model reads, and the characters kept of each.
    history_max_messages: Annotated[PositiveInt, InFile("runs.message_history.max_messages")]
    history_max_message_chars: Annotated[
        PositiveInt, InFile("runs.message_history.max_message_chars")
    ]
    # The last messages of an interview that the interviewer and the persona read.
    history_max_interview_messages: Annotated[
        PositiveInt, InFile("runs.message_history.max_interview_messages")
    ]
