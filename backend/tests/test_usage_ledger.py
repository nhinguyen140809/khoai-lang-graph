"""The ledger of the costs and the budgets in the database: they write in the transaction of the
caller, so a cost stays only when the change that it belongs to is committed."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session

from khoailanggraph.composition import table_registry  # noqa: F401 - registers the tables
from khoailanggraph.modules.usage import BudgetPeriod, CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.usage.adapters import (
    budget_repository,
    cost_ledger,
    sync_budget_repository,
    sync_cost_ledger,
)
from khoailanggraph.modules.usage.infrastructure.tables import BudgetRow, CostEntryRow
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from sqlalchemy import Engine

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
NEXT_YEAR = NOW.replace(year=2027)
USER = UserId(uuid4())


def _entry(source_id: UUID, cost_usd: float, output_tokens: int = 0) -> CostEntry:
    return CostEntry(
        user_id=USER,
        project_id=ProjectId(uuid4()),
        source=CostSource.RUN_STEP,
        source_id=source_id,
        agent_role=None,
        model_id=None,
        usage=UsageTotals(output_tokens=output_tokens, cost_usd=cost_usd),
        occurred_at=NOW,
    )


def _engine(tmp_path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{tmp_path / 'usage.db'}")
    Base.metadata.create_all(engine)
    return engine


def _counts(engine: Engine) -> tuple[int, int]:
    with Session(engine) as session:
        entries = session.scalar(select(func.count()).select_from(CostEntryRow))
        budgets = session.scalar(select(func.count()).select_from(BudgetRow))
    return entries or 0, budgets or 0


def test_a_cost_goes_with_the_transaction_of_the_caller(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    with Session(engine) as session:
        sync_cost_ledger(session).record(_entry(uuid4(), 1.0))
        session.add(BudgetRow(user_id=USER, period=BudgetPeriod.MONTH, limit_usd=5.0))
        session.rollback()
    rolled_back = _counts(engine)
    with Session(engine) as session:
        sync_cost_ledger(session).record(_entry(uuid4(), 1.0))
        session.add(BudgetRow(user_id=USER, period=BudgetPeriod.MONTH, limit_usd=5.0))
        session.commit()

    assert (rolled_back, _counts(engine)) == ((0, 0), (1, 1))


async def test_a_cost_recorded_by_an_awaiting_caller_goes_with_its_transaction(
    tmp_path: Path,
) -> None:
    _engine(tmp_path)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'usage.db'}")
    async with AsyncSession(engine) as session:
        await cost_ledger(session).record(_entry(uuid4(), 1.0))
        await session.rollback()
    async with AsyncSession(engine) as session:
        rolled_back = await cost_ledger(session).spent_usd_of_user_in(
            USER, NOW, NOW.replace(year=2027)
        )
        await cost_ledger(session).record(_entry(uuid4(), 2.0))
        await session.commit()
    async with AsyncSession(engine) as session:
        committed = await cost_ledger(session).spent_usd_of_user_in(
            USER, NOW, NOW.replace(year=2027)
        )
    await engine.dispose()

    assert (rolled_back, committed) == (0.0, 2.0)


def test_the_usage_of_each_source_adds_up_its_costs(tmp_path: Path) -> None:
    step, other_step, idle_step = uuid4(), uuid4(), uuid4()
    with Session(_engine(tmp_path)) as session:
        ledger = sync_cost_ledger(session)
        for entry in (_entry(step, 0.25, 3), _entry(step, 0.5, 4), _entry(other_step, 1.0, 1)):
            ledger.record(entry)
        usage = ledger.usage_of_sources([step, other_step, idle_step])

    assert usage == {
        step: UsageTotals(output_tokens=7, cost_usd=0.75),
        other_step: UsageTotals(output_tokens=1, cost_usd=1.0),
    }


async def test_a_budget_is_read_for_its_user_and_period(tmp_path: Path) -> None:
    sync_engine = _engine(tmp_path)
    with Session(sync_engine) as session:
        session.add(BudgetRow(user_id=USER, period=BudgetPeriod.MONTH, limit_usd=5.0))
        session.commit()
        sync_limits = (
            sync_budget_repository(session).limit_usd_of(USER, BudgetPeriod.MONTH),
            sync_budget_repository(session).limit_usd_of(UserId(uuid4()), BudgetPeriod.MONTH),
        )
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'usage.db'}")
    async with AsyncSession(engine) as session:
        limit = await budget_repository(session).limit_usd_of(USER, BudgetPeriod.MONTH)
    await engine.dispose()

    assert (sync_limits, limit) == ((5.0, None), 5.0)
