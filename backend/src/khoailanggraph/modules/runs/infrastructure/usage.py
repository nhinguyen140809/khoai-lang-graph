"""The usage and the cost of the runs of a user: the runs of a period, their total, and what the
user spent in the month beside a run that walks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.assistant.infrastructure.tables import ReplyCostRow
from khoailanggraph.modules.model_access import Usage, add_usage, usage_of, zero_usage
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.usage import month_of
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from sqlalchemy import Select
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import UserId


def runs_of_user_in(user_id: UserId, start: datetime, end: datetime) -> Select[RunRow]:
    """The runs the user started in a period of time, by the time they were created."""
    return select(RunRow).where(
        RunRow.started_by == user_id,
        RunRow.created_at >= start.replace(tzinfo=None),
        RunRow.created_at < end.replace(tzinfo=None),
    )


def total_usage(runs: list[RunRow]) -> Usage:
    """The sum of the usage of some runs."""
    total = zero_usage()
    for run in runs:
        total = add_usage(total, usage_of(run.usage_json))
    return total


def _reply_costs_of_user_in(
    user_id: UserId, start: datetime, end: datetime
) -> Select[ReplyCostRow]:
    return select(ReplyCostRow).where(
        ReplyCostRow.user_id == user_id,
        ReplyCostRow.created_at >= start.replace(tzinfo=None),
        ReplyCostRow.created_at < end.replace(tzinfo=None),
    )


def _cost_of_replies(costs: Iterable[ReplyCostRow]) -> float:
    return sum(usage_of(cost.usage_json)["cost_usd"] for cost in costs)


def spent_beside(session: Session, run: RunRow) -> float:
    """What the user spent this month beside a run, in US dollars: the other runs and the turns of
    the assistant that no run holds."""
    start, end = month_of(utcnow())
    others = session.scalars(
        runs_of_user_in(run.started_by, start, end).where(RunRow.id != run.id)
    ).all()
    turns = session.scalars(_reply_costs_of_user_in(run.started_by, start, end))
    return total_usage(list(others))["cost_usd"] + _cost_of_replies(turns)
