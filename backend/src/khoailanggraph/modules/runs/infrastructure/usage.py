"""Usage and cost of the runs of a user: the totals the budget and `GET /me/usage` read."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from khoailanggraph.modules.assistant.infrastructure.tables import ReplyCostRow
from khoailanggraph.modules.model_access import Usage, add_usage, usage_of, zero_usage
from khoailanggraph.modules.runs.infrastructure import calendar_months
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import UserId


def month_bounds(month: str | None = None) -> tuple[datetime, datetime]:
    """The first moment of a calendar month in UTC (`YYYY-MM`, the current month by default) and
    the first moment of the next month."""
    if month is not None:
        return calendar_months.iso_month_bounds(month)
    now = utcnow()
    return calendar_months.month_bounds(now.year, now.month)


def runs_of_user_in(user_id: UserId, start: datetime, end: datetime) -> Select[Any]:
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


async def reply_costs_in(
    session: AsyncSession, user_id: UserId, start: datetime, end: datetime
) -> list[ReplyCostRow]:
    """The messages the assistant replied to for the user in a period of time."""
    return list((await session.scalars(_reply_costs_of_user_in(user_id, start, end))).all())


def _cost_of_replies(costs: Iterable[ReplyCostRow]) -> float:
    return sum(usage_of(cost.usage_json)["cost_usd"] for cost in costs)


async def assistant_spend_of(
    session: AsyncSession, user_id: UserId, start: datetime, end: datetime
) -> float:
    """What the assistant cost this user in the period.

    The assistant is called before any run exists, so its price is on no run step: a budget that
    counted only runs would let a user spend past it by talking to the assistant.
    """
    return _cost_of_replies(await reply_costs_in(session, user_id, start, end))


def spent_beside(session: Session, run: RunRow) -> float:
    """What the user spent this month beside a run, in US dollars: the other runs and the turns of
    the assistant that no run holds."""
    start, end = month_bounds()
    others = session.scalars(
        runs_of_user_in(run.started_by, start, end).where(RunRow.id != run.id)
    ).all()
    turns = session.scalars(_reply_costs_of_user_in(run.started_by, start, end))
    return total_usage(list(others))["cost_usd"] + _cost_of_replies(turns)
