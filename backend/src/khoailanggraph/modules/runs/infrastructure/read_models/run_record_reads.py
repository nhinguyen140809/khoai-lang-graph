"""The rows of a run that the routes of the runs list: the runs of a thread, the steps, the event
log, the directives and the interrupts of a run, each read as the page or the list that a route
returns."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.runs.infrastructure.tables import (
    DirectiveRow,
    HumanDecisionRow,
    InterruptRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.shared.database.paging import fetch_page

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus
    from khoailanggraph.shared.ids.random_ids import UUID
    from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId


async def run_rows_of_thread(
    db: AsyncSession,
    thread_id: ThreadId,
    *,
    workflow_name: str | None,
    cursor: int,
    limit: int,
) -> tuple[Sequence[RunRow], int | None]:
    """A page of the runs of a thread, newest first: every run, or only those of one workflow."""
    statement = (
        select(RunRow)
        .where(RunRow.thread_id == thread_id)
        .order_by(RunRow.created_at.desc(), RunRow.id)
    )
    if workflow_name is not None:
        statement = statement.where(RunRow.workflow_name == workflow_name)
    return await fetch_page(db, statement, cursor=cursor, limit=limit)


async def step_rows_of_run(
    db: AsyncSession, run_id: RunId, *, cursor: int, limit: int
) -> tuple[Sequence[RunStepRow], int | None]:
    """A page of the steps of a run, in order."""
    statement = select(RunStepRow).where(RunStepRow.run_id == run_id).order_by(RunStepRow.sequence)
    return await fetch_page(db, statement, cursor=cursor, limit=limit)


async def event_rows_after(db: AsyncSession, run_id: RunId, sequence: int) -> list[RunEventRow]:
    """The events of a run that come after `sequence`, in order."""
    result = await db.execute(
        select(RunEventRow)
        .where(RunEventRow.run_id == run_id, RunEventRow.sequence > sequence)
        .order_by(RunEventRow.sequence)
    )
    return list(result.scalars())


async def directive_rows_of_run(
    db: AsyncSession, run_id: RunId, *, cursor: int, limit: int
) -> tuple[Sequence[DirectiveRow], int | None]:
    """A page of the directives of a run, ordered by iteration."""
    statement = (
        select(DirectiveRow)
        .where(DirectiveRow.run_id == run_id)
        .order_by(DirectiveRow.iteration, DirectiveRow.created_at, DirectiveRow.id)
    )
    return await fetch_page(db, statement, cursor=cursor, limit=limit)


async def latest_step_row_with_state(db: AsyncSession, run_id: RunId) -> RunStepRow | None:
    """The latest step of a run whose state its walk kept."""
    return await db.scalar(
        select(RunStepRow)
        .where(RunStepRow.run_id == run_id, RunStepRow.checkpoint_id.is_not(None))
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )


async def step_row(db: AsyncSession, step_id: UUID) -> RunStepRow | None:
    """A step by its id."""
    return await db.get(RunStepRow, step_id)


async def refreshed_run_row(db: AsyncSession, run_id: RunId) -> RunRow:
    """A run as the database holds it now, after the code that started it wrote its change."""
    row = await db.get_one(RunRow, run_id)
    await db.refresh(row)
    return row


async def interrupt_rows_of_run(
    db: AsyncSession,
    run_id: RunId,
    *,
    status: InterruptStatus | None,
    cursor: int,
    limit: int,
) -> tuple[Sequence[InterruptRow], int | None]:
    """A page of the interrupts of a run, the oldest first, or only those in one status."""
    statement = select(InterruptRow).where(InterruptRow.run_id == run_id)
    if status is not None:
        statement = statement.where(InterruptRow.status == status)
    statement = statement.order_by(InterruptRow.created_at, InterruptRow.id)
    return await fetch_page(db, statement, cursor=cursor, limit=limit)


async def decisions_by_interrupt(db: AsyncSession, run_id: RunId) -> dict[UUID, HumanDecisionRow]:
    """The decisions of the people on a run, by the interrupt each resolved."""
    rows = await db.scalars(select(HumanDecisionRow).where(HumanDecisionRow.run_id == run_id))
    return {decision.interrupt_id: decision for decision in rows.all()}
