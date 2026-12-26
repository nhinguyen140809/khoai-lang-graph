"""The limits that a run checks before each call of a model. Each raises the error that ends the
run once its limit is reached; a call is made only when none does."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.modules.usage import BudgetStatus, month_of
from khoailanggraph.modules.workflow import RunLimitError
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from datetime import timedelta

    from khoailanggraph.modules.execution.infrastructure.run_walk import RunWalk
    from khoailanggraph.modules.execution.infrastructure.step_execution import StepExecution


class CallGuard(Protocol):
    """One limit checked before a call of a model."""

    def check(self) -> None:
        """Raise `RunLimitError` once the limit is reached."""
        ...


class StepTimeGuard(CallGuard):
    """A step runs at most for its time limit."""

    def __init__(self, steps: StepExecution, step_timeout: timedelta) -> None:
        self._steps = steps
        self._step_timeout = step_timeout

    def check(self) -> None:
        """Stop the step that ran longer than its time limit."""
        limit_seconds = self._step_timeout.total_seconds()
        if self._steps.step is not None and time.monotonic() - self._steps.started > limit_seconds:
            msg = messages.STEP_TOO_LONG.format(seconds=limit_seconds)
            raise RunLimitError(ErrorCode.TIMEOUT, msg)


class RunCostGuard(CallGuard):
    """A run costs at most its cost limit, when it has one."""

    def __init__(self, walk: RunWalk) -> None:
        self._walk = walk

    def check(self) -> None:
        """Stop the run that spent its cost limit."""
        limit = self._walk.limits.max_cost_usd
        if limit is not None and self._walk.run_usage["cost_usd"] >= limit:
            msg = messages.RUN_COST_LIMIT.format(limit=limit)
            raise RunLimitError(ErrorCode.COST_LIMIT_EXCEEDED, msg)


class MonthBudgetGuard(CallGuard):
    """The calls of a user cost at most the budget of the month, when the user has one. The spend
    is read before each call, so the costs of the other runs and replies of the user count as soon
    as they are committed."""

    def __init__(self, walk: RunWalk) -> None:
        self._walk = walk

    def check(self) -> None:
        """Stop the run once the costs of the user in this month spent the budget."""
        budget = self._walk.month_budget
        if budget is None:
            return
        start, end = month_of(utcnow())
        spent = self._walk.costs.spent_usd_of_user_in(self._walk.run.started_by, start, end)
        if BudgetStatus(budget_usd=budget, spent_usd=spent).is_spent():
            msg = messages.MONTH_BUDGET_SPENT.format(budget=budget)
            raise RunLimitError(ErrorCode.BUDGET_EXCEEDED, msg)
