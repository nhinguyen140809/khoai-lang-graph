"""The tokens and the cost of a user in a calendar month, from the steps of their runs and the
replies of the assistant, against their budget."""

from __future__ import annotations

import operator
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.accounts import accounts_facade
from khoailanggraph.modules.model_access import Usage, add_usage, usage_of, zero_usage
from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.infrastructure import calendar_months
from khoailanggraph.modules.runs.infrastructure import usage as run_usage
from khoailanggraph.modules.runs.infrastructure.tables import RunRow, RunStepRow
from khoailanggraph.modules.runs.infrastructure.usage_schemas import (
    UsageGroupSchema,
    UsageResponse,
    UsageTotalsSchema,
)
from khoailanggraph.modules.workflow import ASSISTANT_ROLE
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.errors import invalid_request

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import ProjectId


GROUPS = ("day", "project", "agent_role", "model")
# The group of the days, which is ordered by day rather than by cost.
_DAY_GROUP = "day"


def _totals(usage: Usage) -> UsageTotalsSchema:
    return UsageTotalsSchema(**usage)


async def usage_of_month(
    session: AsyncSession,
    user_id: UUID,
    month: str | None,
    group_by: str | None,
    default_budget_usd: float | None,
) -> UsageResponse:
    """The tokens and the cost of the user in a month: the total and, when asked, the groups.
    A user with no budget of their own has the default."""
    if month is not None and not calendar_months.is_iso_month(month):
        raise invalid_request(messages.MONTH_INVALID)
    if group_by is not None and group_by not in GROUPS:
        raise invalid_request(messages.GROUP_INVALID.format(groups=", ".join(GROUPS)))
    start, end = run_usage.month_bounds(month)
    rows = (
        await session.execute(
            select(RunStepRow, RunRow.project_id)
            .join(RunRow, RunRow.id == RunStepRow.run_id)
            .where(
                RunRow.started_by == user_id,
                RunStepRow.started_at >= start.replace(tzinfo=None),
                RunStepRow.started_at < end.replace(tzinfo=None),
            )
        )
    ).all()
    total = zero_usage()
    groups: dict[str, Usage] = {}

    def add(
        usage: Usage,
        day: str,
        project_id: ProjectId,
        agent_role: AgentRole | None,
        model: str | None,
    ) -> None:
        nonlocal total
        total = add_usage(total, usage)
        key = {
            "day": day,
            "project": str(project_id),
            "agent_role": agent_role,
            "model": model,
        }.get(group_by or "")
        if key is not None:
            groups[key] = add_usage(groups.get(key, zero_usage()), usage)

    for step, project_id in rows:
        add(
            usage_of(step.usage_json),
            calendar_months.iso_day(step.started_at),
            project_id,
            None if step.agent_role is None else AgentRole(step.agent_role),
            step.model_id,
        )
    # The assistant answers before any run exists, so its turns stand beside the steps rather than
    # under one: without them the view would show a smaller month than the one that was spent.
    for cost in await run_usage.reply_costs_in(session, user_id, start, end):
        add(
            usage_of(cost.usage_json),
            calendar_months.iso_day(cost.created_at),
            cost.project_id,
            ASSISTANT_ROLE,
            cost.model_id,
        )
    ordered = sorted(
        groups.items(),
        key=(operator.itemgetter(0))
        if group_by == _DAY_GROUP
        else (lambda pair: (-pair[1]["cost_usd"], pair[0])),
    )
    own_budget = await accounts_facade(session).monthly_budget_usd(user_id)
    budget = own_budget if own_budget is not None else default_budget_usd
    return UsageResponse(
        month=calendar_months.iso_month(start),
        budget_usd=budget,
        total=_totals(total),
        groups=[UsageGroupSchema(key=key, usage=_totals(usage)) for key, usage in ordered],
    )
