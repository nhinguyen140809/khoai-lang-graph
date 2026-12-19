"""Usage and cost of the runs of a user: the totals the budget and `GET /me/usage` read."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from khoailanggraph.features.assistant.models import AssistantTurnRow
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.llm.usage import Usage, add_usage, usage_of, zero_usage
from khoailanggraph.platform.clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Iterable
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


def month_bounds(month: str | None = None) -> tuple[datetime, datetime]:
    """The first moment of a calendar month in UTC (`YYYY-MM`, the current month by default) and
    the first moment of the next month."""
    now = utcnow()
    year, number = (now.year, now.month) if month is None else map(int, month.split("-"))
    start = datetime(year, number, 1, tzinfo=UTC)
    end = datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=UTC)  # noqa: PLR2004 - older than the rule
    return start, end


def runs_of_user_in(user_id: UUID, start: datetime, end: datetime) -> Select[Any]:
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


def _turns_of_user_in(user_id: UUID, start: datetime, end: datetime) -> Select[AssistantTurnRow]:
    return select(AssistantTurnRow).where(
        AssistantTurnRow.user_id == user_id,
        AssistantTurnRow.created_at >= start.replace(tzinfo=None),
        AssistantTurnRow.created_at < end.replace(tzinfo=None),
    )


async def assistant_turns_in(
    session: AsyncSession, user_id: UUID, start: datetime, end: datetime
) -> list[AssistantTurnRow]:
    """The messages the assistant answered for the user in a period of time."""
    return list((await session.scalars(_turns_of_user_in(user_id, start, end))).all())


def _cost_of_turns(turns: Iterable[AssistantTurnRow]) -> float:
    return sum(usage_of(turn.usage_json)["cost_usd"] for turn in turns)


async def assistant_spend_of(
    session: AsyncSession, user_id: UUID, start: datetime, end: datetime
) -> float:
    """What the assistant cost this user in the period.

    The assistant is called before any run exists, so its price is on no run step: a budget that
    counted only runs would let a user spend past it by talking to the assistant.
    """
    return _cost_of_turns(await assistant_turns_in(session, user_id, start, end))


def spent_beside(session: Session, run: RunRow) -> float:
    """What the user spent this month beside a run, in US dollars: the other runs and the turns of
    the assistant that no run holds."""
    start, end = month_bounds()
    others = session.scalars(
        runs_of_user_in(run.started_by, start, end).where(RunRow.id != run.id)
    ).all()
    turns = session.scalars(_turns_of_user_in(run.started_by, start, end))
    return total_usage(list(others))["cost_usd"] + _cost_of_turns(turns)
