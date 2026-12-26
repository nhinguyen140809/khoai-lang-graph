"""The usage of a month and the budget check, over a ledger of costs and budgets kept in memory."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from khoailanggraph.modules.usage import (
    BudgetCheck,
    BudgetPeriod,
    BudgetRepository,
    BudgetStatus,
    CostEntry,
    CostLedger,
    CostSource,
    UsageTotals,
)
from khoailanggraph.modules.usage.application.budget_setting import BudgetSetting
from khoailanggraph.modules.usage.application.usage_report import UsageReport
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence
    from uuid import UUID

NOW = datetime(2026, 3, 15, 12, tzinfo=UTC)
USER = UserId(uuid4())
PROJECT = ProjectId(uuid4())
OTHER_PROJECT = ProjectId(uuid4())


class InMemoryCostLedger(CostLedger):
    def __init__(self, *entries: CostEntry) -> None:
        self.entries = list(entries)

    async def record(self, entry: CostEntry) -> None:
        self.entries.append(entry)

    async def entries_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostEntry]:
        return [
            entry
            for entry in self.entries
            if entry.user_id == user_id and start <= entry.occurred_at < end
        ]

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        entries = await self.entries_of_user_in(user_id, start, end)
        return sum(entry.usage.cost_usd for entry in entries)

    async def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        totals: dict[UUID, UsageTotals] = {}
        for entry in self.entries:
            if entry.source_id in source_ids:
                totals[entry.source_id] = totals.get(entry.source_id, UsageTotals()).plus(
                    entry.usage
                )
        return totals


class FakeBudgetRepository(BudgetRepository):
    def __init__(self, budget_usd: float | None) -> None:
        self.budget_usd = budget_usd

    async def limit_usd_of(self, user_id: UserId, period: BudgetPeriod) -> float | None:
        return self.budget_usd

    async def set_limit_usd(
        self, user_id: UserId, period: BudgetPeriod, limit_usd: float | None
    ) -> None:
        self.budget_usd = limit_usd


def _entry(
    occurred_at: datetime,
    cost_usd: float,
    *,
    project_id: ProjectId = PROJECT,
    role: str | None = "writer",
) -> CostEntry:
    return CostEntry(
        user_id=USER,
        project_id=project_id,
        source=CostSource.RUN_STEP,
        source_id=uuid4(),
        agent_role=None if role is None else AgentRole(role),
        model_id=ModelId("model-a"),
        usage=UsageTotals(input_tokens=10, cost_usd=cost_usd),
        occurred_at=occurred_at,
    )


def _day(day: int, month: int = 3) -> datetime:
    return datetime(2026, month, day, tzinfo=UTC)


def _check(
    ledger: CostLedger, *, own_budget_usd: float | None, default_budget_usd: float | None = None
) -> BudgetCheck:
    return BudgetCheck(
        ledger,
        FakeBudgetRepository(own_budget_usd),
        default_budget_usd=default_budget_usd,
        clock=lambda: NOW,
    )


def test_totals_add_up_and_take_away_to_the_millionth() -> None:
    first = UsageTotals(input_tokens=1, cost_usd=0.1)
    total = first.plus(UsageTotals(input_tokens=2, cost_usd=0.2))
    assert total == UsageTotals(input_tokens=3, cost_usd=0.3)
    assert total.minus(first) == UsageTotals(input_tokens=2, cost_usd=0.2)
    assert total.minus(total).is_zero()


def test_a_budget_is_spent_once_the_spend_reaches_it_and_none_is_never_spent() -> None:
    assert BudgetStatus(budget_usd=2.0, spent_usd=2.0).is_spent()
    assert BudgetStatus(budget_usd=2.0, spent_usd=2.5).left_usd == 0.0
    assert not BudgetStatus(budget_usd=None, spent_usd=9.0).is_spent()


async def test_the_spend_of_the_month_counts_only_the_calls_of_the_month() -> None:
    ledger = InMemoryCostLedger(
        _entry(_day(1), 1.0), _entry(_day(28, month=2), 4.0), _entry(_day(2), 0.5)
    )
    status = await _check(ledger, own_budget_usd=None).status_of(USER)
    assert status.spent_usd == pytest.approx(1.5)


async def test_a_spent_budget_is_refused() -> None:
    check = _check(InMemoryCostLedger(_entry(_day(1), 2.0)), own_budget_usd=2.0)
    with pytest.raises(AppError) as raised:
        await check.ensure_left(USER)
    assert raised.value.code == ErrorCode.BUDGET_EXCEEDED


async def test_a_user_without_a_budget_has_the_default_and_no_default_means_no_limit() -> None:
    ledger = InMemoryCostLedger(_entry(_day(1), 5.0))
    assert await _check(ledger, own_budget_usd=None, default_budget_usd=3.0).budget_of(USER) == 3.0
    await _check(ledger, own_budget_usd=None).ensure_left(USER)


async def test_the_report_groups_by_cost_with_the_highest_first() -> None:
    ledger = InMemoryCostLedger(
        _entry(_day(1), 1.0), _entry(_day(2), 3.0, project_id=OTHER_PROJECT), _entry(_day(3), 1.0)
    )
    report = UsageReport(ledger, _check(ledger, own_budget_usd=10.0), clock=lambda: NOW)
    usage = await report.of_month(USER, "2026-03", "project")
    assert [group.key for group in usage.groups] == [str(OTHER_PROJECT), str(PROJECT)]
    assert (usage.month, usage.budget_usd, usage.total.cost_usd) == ("2026-03", 10.0, 5.0)


async def test_the_report_orders_the_days_and_leaves_out_a_use_without_the_group() -> None:
    ledger = InMemoryCostLedger(
        _entry(_day(3), 1.0), _entry(_day(1), 2.0), _entry(_day(2), 9.0, role=None)
    )
    report = UsageReport(ledger, _check(ledger, own_budget_usd=None), clock=lambda: NOW)
    days = await report.of_month(USER, None, "day")
    roles = await report.of_month(USER, None, "agent_role")
    assert [group.key for group in days.groups] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    assert [group.key for group in roles.groups] == ["writer"]
    assert roles.total.cost_usd == 12.0


@pytest.mark.parametrize(("month", "group_by"), [("2026-3", None), (None, "week")])
async def test_the_report_refuses_a_bad_month_or_group(
    month: str | None, group_by: str | None
) -> None:
    ledger = InMemoryCostLedger()
    report = UsageReport(ledger, _check(ledger, own_budget_usd=None), clock=lambda: NOW)
    with pytest.raises(AppError) as raised:
        await report.of_month(USER, month, group_by)
    assert raised.value.code == ErrorCode.INVALID_REQUEST


async def test_a_budget_that_is_set_applies_and_removing_it_brings_back_the_default() -> None:
    budgets = FakeBudgetRepository(None)
    check = BudgetCheck(InMemoryCostLedger(), budgets, default_budget_usd=10.0, clock=lambda: NOW)
    setting = BudgetSetting(budgets, check)

    assert await setting.set_month(USER, 25.0) == 25.0
    assert await setting.set_month(USER, None) == 10.0


async def test_a_negative_budget_is_refused() -> None:
    budgets = FakeBudgetRepository(None)
    check = BudgetCheck(InMemoryCostLedger(), budgets, default_budget_usd=None, clock=lambda: NOW)

    with pytest.raises(AppError) as raised:
        await BudgetSetting(budgets, check).set_month(USER, -1.0)

    assert raised.value.code == ErrorCode.VALIDATION_FAILED
