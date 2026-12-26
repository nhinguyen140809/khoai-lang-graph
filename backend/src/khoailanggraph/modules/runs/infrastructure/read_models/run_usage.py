"""What the runs and their steps cost, read from the ledger of the usage: the cost of a run is
the sum of the costs of its steps."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.runs.infrastructure.tables import RunStepRow
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.modules.usage.adapters import cost_ledger, sync_cost_ledger

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import RunId


async def usage_of_runs(db: AsyncSession, run_ids: Collection[RunId]) -> dict[RunId, UsageTotals]:
    """What each run cost, with one read of the steps and one of the ledger for them all."""
    statement = select(RunStepRow.id, RunStepRow.run_id).where(RunStepRow.run_id.in_(run_ids))
    steps = (await db.execute(statement)).all()
    by_step = await cost_ledger(db).usage_of_sources([step.id for step in steps])
    return _sum_by_run(run_ids, [(step.id, step.run_id) for step in steps], by_step)


async def usage_of_run(db: AsyncSession, run_id: RunId) -> UsageTotals:
    """What one run cost."""
    return (await usage_of_runs(db, [run_id]))[run_id]


async def usage_of_steps(
    db: AsyncSession, step_ids: Collection[UUID]
) -> Mapping[UUID, UsageTotals]:
    """What each step cost; a step with no cost is left out."""
    return await cost_ledger(db).usage_of_sources(step_ids)


def sync_usage_of_run(session: Session, run_id: RunId) -> UsageTotals:
    """What one run cost, for a caller that does not await."""
    step_ids = session.scalars(select(RunStepRow.id).where(RunStepRow.run_id == run_id)).all()
    by_step = sync_cost_ledger(session).usage_of_sources(step_ids)
    return _sum_by_run([run_id], [(step_id, run_id) for step_id in step_ids], by_step)[run_id]


def _sum_by_run(
    run_ids: Collection[RunId],
    steps: list[tuple[UUID, RunId]],
    by_step: Mapping[UUID, UsageTotals],
) -> dict[RunId, UsageTotals]:
    totals = dict.fromkeys(run_ids, UsageTotals())
    for step_id, run_id in steps:
        if (usage := by_step.get(step_id)) is not None:
            totals[run_id] = totals[run_id].plus(usage)
    return totals
