"""The tokens and the cost of a user in a calendar month, from every source of costs, against
their budget."""

from __future__ import annotations

import operator
from typing import TYPE_CHECKING

from khoailanggraph.modules.usage.domain import calendar_months, messages
from khoailanggraph.modules.usage.domain.month_usage import GroupUsage, MonthUsage
from khoailanggraph.modules.usage.domain.usage_group import UsageGroup
from khoailanggraph.modules.usage.domain.usage_totals import UsageTotals
from khoailanggraph.shared.types.errors import invalid_request

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.usage.application.budget_check import BudgetCheck
    from khoailanggraph.modules.usage.application.ports import CostReads
    from khoailanggraph.modules.usage.domain.cost_record import CostRecord
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.clock import Clock


class UsageReport:
    """The usage of a user in a month: the total and, when asked, the groups. The sources of costs
    are added in their order."""

    def __init__(self, costs: Sequence[CostReads], budget: BudgetCheck, *, clock: Clock) -> None:
        self._costs = costs
        self._budget = budget
        self._clock = clock

    async def of_month(
        self, user_id: UserId, month: str | None, group_by: str | None
    ) -> MonthUsage:
        """The usage of the user in `month` (`YYYY-MM`, the current month by default), grouped by
        `group_by` when it names a group."""
        if month is not None and not calendar_months.is_iso_month(month):
            raise invalid_request(messages.MONTH_INVALID)
        group = _group_of(group_by)
        start, end = (
            calendar_months.month_of(self._clock())
            if month is None
            else calendar_months.iso_month_bounds(month)
        )
        total = UsageTotals()
        groups: dict[str, UsageTotals] = {}
        for source in self._costs:
            for record in await source.records_of_user_in(user_id, start, end):
                total = total.plus(record.usage)
                key = None if group is None else _key_of(record, group)
                if key is not None:
                    groups[key] = groups.get(key, UsageTotals()).plus(record.usage)
        ordered = sorted(
            groups.items(),
            key=(operator.itemgetter(0))
            if group is UsageGroup.DAY
            else (lambda pair: (-pair[1].cost_usd, pair[0])),
        )
        return MonthUsage(
            month=calendar_months.iso_month(start),
            budget_usd=await self._budget.budget_of(user_id),
            total=total,
            groups=tuple(GroupUsage(key=key, usage=usage) for key, usage in ordered),
        )


def _group_of(group_by: str | None) -> UsageGroup | None:
    """The group that `group_by` names; a request that names none of them is refused."""
    if group_by is None:
        return None
    if group_by not in UsageGroup:
        groups = ", ".join(UsageGroup)
        raise invalid_request(messages.GROUP_INVALID.format(groups=groups))
    return UsageGroup(group_by)


def _key_of(record: CostRecord, group: UsageGroup) -> str | None:
    """The key of the group that a use falls in; None when the use names nothing of the group."""
    match group:
        case UsageGroup.DAY:
            return calendar_months.iso_day(record.occurred_at)
        case UsageGroup.PROJECT:
            return str(record.project_id)
        case UsageGroup.AGENT_ROLE:
            return record.agent_role
        case UsageGroup.MODEL:
            return record.model_id
