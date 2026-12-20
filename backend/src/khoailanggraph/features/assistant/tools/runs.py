"""The reads about the runs of the project: how the last one stands, their limits and their cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.agents import workflows
from khoailanggraph.domain.run_config import ExecutionConfig, RunParameters
from khoailanggraph.domain.statuses import StepStatus
from khoailanggraph.features.runs import usage as run_usage
from khoailanggraph.features.runs.models import RunRow, RunStepRow
from khoailanggraph.platform.json_bytes import read_object
from khoailanggraph.shared.text import truncate

from .text import ANSWER_LIMIT

if TYPE_CHECKING:
    from .registry import ToolContext


async def latest_run(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """How the last run of the project stands, and why it failed when it did."""
    run = await ctx.session.scalar(
        select(RunRow)
        .where(
            RunRow.project_id == ctx.project.id,
            RunRow.workflow_name == workflows.MAIN_WORKFLOW.name,
        )
        .order_by(RunRow.created_at.desc(), RunRow.number.desc())
        .limit(1)
    )
    if run is None:
        return "This project has not run yet."
    lines = [f"run {run.number}: {run.status}, stage {run.current_stage}, {run.step_count} steps"]
    if run.error_message:
        lines.append(f"error {run.error_code} at {run.error_stage}: {run.error_message}")
    failed = await ctx.session.scalar(
        select(RunStepRow)
        .where(RunStepRow.run_id == run.id, RunStepRow.status == StepStatus.FAILED)
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )
    if failed is not None and failed.error:
        lines.append(f"the step that failed: {failed.node} ({failed.stage}): {failed.error}")
    return truncate("\n".join(lines), ANSWER_LIMIT)


async def budget_left(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """What the month cost so far, against the budget of the user."""
    start, end = run_usage.month_bounds()
    runs = await ctx.session.scalars(run_usage.runs_of_user_in(ctx.user.id, start, end))
    spent = run_usage.total_usage(list(runs))["cost_usd"]
    spent += await run_usage.assistant_spend_of(ctx.session, ctx.user.id, start, end)
    budget = (
        ctx.user.monthly_budget_usd
        if ctx.user.monthly_budget_usd is not None
        else ctx.default_budget_usd
    )
    if budget is None:
        return f"spent {spent:.2f} US dollars this month, with no budget set"
    return f"spent {spent:.2f} of {float(budget):.2f} US dollars this month"


async def run_settings(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001, RUF029 - older than the rule
    """The limits the workflow of this project runs under, the effective value of each one.

    A limit the project does not set falls back to the server default, so the answer names the
    number that a run would really use.
    """
    config = read_object(ctx.project.run_config_json)
    values = RunParameters.model_validate(config.get("parameters") or {}).model_dump()
    limits = ExecutionConfig.model_validate(config)
    cost = limits.max_cost_usd
    lines = [
        f"- max steps in one run: {limits.max_steps}",
        f"- cost limit in one run: {'none' if cost is None else f'{cost} US dollars'}",
        *[f"- {name.replace('_', ' ')}: {value}" for name, value in values.items()],
    ]
    return "\n".join(lines)
