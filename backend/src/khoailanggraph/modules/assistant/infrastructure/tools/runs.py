"""The reads about the runs of the project: how the last one stands, and what they cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.accounts import accounts_facade
from khoailanggraph.modules.model_access import usage_of
from khoailanggraph.modules.runs import InterruptStatus
from khoailanggraph.modules.runs.infrastructure import usage as run_usage
from khoailanggraph.modules.runs.infrastructure.tables import InterruptRow, RunRow, RunStepRow
from khoailanggraph.modules.workflow import MAIN_WORKFLOW, StepStatus
from khoailanggraph.shared.database.json_bytes import read_list
from khoailanggraph.shared.text import truncate

from .text import one_line

if TYPE_CHECKING:
    from .registry import ToolContext


async def latest_run(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """How the last run of the project stands: its cost, the review that waits for the user, and
    why it failed when it did."""
    run = await ctx.session.scalar(
        select(RunRow)
        .where(
            RunRow.project_id == ctx.project.id,
            RunRow.workflow_name == MAIN_WORKFLOW.name,
        )
        .order_by(RunRow.created_at.desc(), RunRow.number.desc())
        .limit(1)
    )
    if run is None:
        return "This project has not run yet."
    cost = usage_of(run.usage_json)["cost_usd"]
    lines = [
        (
            f"run {run.number}: {run.status}, stage {run.current_stage}, {run.step_count} steps, "
            f"cost {cost:.2f} US dollars so far"
        )
    ]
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
    lines.extend(await _waiting_review(ctx, run))
    return truncate("\n".join(lines), ctx.limits.assistant_item_max_chars)


async def _waiting_review(ctx: ToolContext, run: RunRow) -> list[str]:
    """What the run asks the user before it goes on, with the answers to choose from."""
    review = await ctx.session.scalar(
        select(InterruptRow)
        .where(InterruptRow.run_id == run.id, InterruptRow.status == InterruptStatus.PENDING)
        .order_by(InterruptRow.created_at.desc())
        .limit(1)
    )
    if review is None:
        return []
    lines = [f"a review waits for the user ({review.node}): {one_line(review.prompt)}"]
    options = _labels(read_list(review.options_json))
    if options:
        lines.append(f"options: {options}")
    questions = read_list(review.questions_json)
    for question in questions:
        choices = _labels(question.get("choices"))
        lines.append(
            f"- question: {one_line(question.get('prompt', ''))}"
            + (f" (choices: {choices})" if choices else "")
        )
    return lines


def _labels(entries: object) -> str:
    """The labels of the options or the choices, on one line."""
    if not isinstance(entries, list):
        return ""
    return ", ".join(one_line(entry.get("label", entry.get("key", ""))) for entry in entries)


async def budget_left(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """What the month cost so far, against the budget of the user."""
    start, end = run_usage.month_bounds()
    runs = await ctx.session.scalars(run_usage.runs_of_user_in(ctx.user_id, start, end))
    spent = run_usage.total_usage(list(runs))["cost_usd"]
    spent += await run_usage.assistant_spend_of(ctx.session, ctx.user_id, start, end)
    own_budget = await accounts_facade(ctx.session).monthly_budget_usd(ctx.user_id)
    budget = own_budget if own_budget is not None else ctx.default_budget_usd
    if budget is None:
        return f"spent {spent:.2f} US dollars this month, with no budget set"
    return f"spent {spent:.2f} of {float(budget):.2f} US dollars this month"
