"""The usage of a month and the budget check, over sources of costs and budgets kept in memory."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from khoailanggraph.modules.usage import (
    BudgetCheck,
    BudgetLimits,
    CostReads,
    CostRecord,
    UsageTotals,
)
from khoailanggraph.modules.usage.application.usage_report import UsageReport
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import ProjectId, UserId
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence

NOW = datetime(2026, 3, 15, 12, tzinfo=UTC)
USER = UserId(uuid4())
PROJECT = ProjectId(uuid4())
OTHER_PROJECT = ProjectId(uuid4())


class InMemoryCostReads(CostReads):
    def __init__(self, *records: CostRecord) -> None:
        self.records = records

    async def records_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostRecord]:
        return [record for record in self.records if start <= record.occurred_at < end]

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        return sum(
            record.usage.cost_usd for record in await self.records_of_user_in(user_id, start, end)
        )


class FakeBudgetLimits(BudgetLimits):
    def __init__(self, budget_usd: float | None) -> None:
        self.budget_usd = budget_usd

    async def monthly_budget_usd(self, user_id: UserId) -> float | None:
        return self.budget_usd


def _record(
    day: int, cost_usd: float, *, project_id: ProjectId = PROJECT, role: str | None = "writer"
) -> CostRecord:
    return CostRecord(
        occurred_at=datetime(2026, 3, day, tzinfo=UTC),
        project_id=project_id,
        agent_role=None if role is None else AgentRole(role),
        model_id=ModelId("model-a"),
        usage=UsageTotals(input_tokens=10, cost_usd=cost_usd),
    )


def _check(
    *sources: CostReads, own_budget_usd: float | None, default_budget_usd: float | None = None
) -> BudgetCheck:
    return BudgetCheck(
        sources,
        FakeBudgetLimits(own_budget_usd),
        default_budget_usd=default_budget_usd,
        clock=lambda: NOW,
    )


def test_totals_add_up_and_keep_the_cost_to_the_millionth() -> None:
    total = UsageTotals(input_tokens=1, cost_usd=0.1).plus(
        UsageTotals(input_tokens=2, cost_usd=0.2)
    )
    assert total == UsageTotals(input_tokens=3, cost_usd=0.3)


async def test_the_spend_of_the_month_adds_every_source() -> None:
    check = _check(
        InMemoryCostReads(_record(1, 1.0)), InMemoryCostReads(_record(2, 0.5)), own_budget_usd=None
    )
    assert await check.spent_this_month(USER) == pytest.approx(1.5)


async def test_a_spent_budget_is_refused() -> None:
    check = _check(InMemoryCostReads(_record(1, 2.0)), own_budget_usd=2.0)
    with pytest.raises(AppError) as raised:
        await check.ensure_left(USER)
    assert raised.value.code == ErrorCode.BUDGET_EXCEEDED


async def test_a_user_without_a_budget_has_the_default_and_no_default_means_no_limit() -> None:
    source = InMemoryCostReads(_record(1, 5.0))
    assert await _check(source, own_budget_usd=None, default_budget_usd=3.0).budget_of(USER) == 3.0
    await _check(source, own_budget_usd=None).ensure_left(USER)


async def test_the_report_groups_by_cost_with_the_highest_first() -> None:
    source = InMemoryCostReads(
        _record(1, 1.0), _record(2, 3.0, project_id=OTHER_PROJECT), _record(3, 1.0)
    )
    report = UsageReport((source,), _check(source, own_budget_usd=10.0), clock=lambda: NOW)
    usage = await report.of_month(USER, "2026-03", "project")
    assert [group.key for group in usage.groups] == [str(OTHER_PROJECT), str(PROJECT)]
    assert (usage.month, usage.budget_usd, usage.total.cost_usd) == ("2026-03", 10.0, 5.0)


async def test_the_report_orders_the_days_and_leaves_out_a_use_without_the_group() -> None:
    source = InMemoryCostReads(_record(3, 1.0), _record(1, 2.0), _record(2, 9.0, role=None))
    report = UsageReport((source,), _check(source, own_budget_usd=None), clock=lambda: NOW)
    days = await report.of_month(USER, None, "day")
    roles = await report.of_month(USER, None, "agent_role")
    assert [group.key for group in days.groups] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    assert [group.key for group in roles.groups] == ["writer"]
    assert roles.total.cost_usd == 12.0


@pytest.mark.parametrize(("month", "group_by"), [("2026-3", None), (None, "week")])
async def test_the_report_refuses_a_bad_month_or_group(
    month: str | None, group_by: str | None
) -> None:
    report = UsageReport((), _check(own_budget_usd=None), clock=lambda: NOW)
    with pytest.raises(AppError) as raised:
        await report.of_month(USER, month, group_by)
    assert raised.value.code == ErrorCode.INVALID_REQUEST
