"""The reads about the runs of the project: how the last one stands, and what they cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts import AccountBudgetLimits
from khoailanggraph.modules.assistant.infrastructure.cost_reads import SqlReplyCostReads
from khoailanggraph.modules.model_access import usage_in
from khoailanggraph.modules.runs import SqlRunCostReads, project_run_reads
from khoailanggraph.modules.usage import BudgetCheck
from khoailanggraph.modules.workflow import MAIN_WORKFLOW
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.text import truncate

from .text import one_line

if TYPE_CHECKING:
    from khoailanggraph.modules.runs import Interrupt

    from .registry import ToolContext


async def latest_run(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """How the last run of the project stands: its cost, the review that waits for the user, and
    why it failed when it did."""
    runs = project_run_reads(ctx.session)
    run = await runs.latest_run(ctx.project.id, MAIN_WORKFLOW.name)
    if run is None:
        return "This project has not run yet."
    cost = usage_in(run.usage)["cost_usd"]
    lines = [
        (
            f"run {run.number}: {run.status}, stage {run.current_stage}, {run.step_count} steps, "
            f"cost {cost:.2f} US dollars so far"
        )
    ]
    failure = run.failure
    if failure is not None and failure.message:
        lines.append(f"error {failure.code} at {failure.stage}: {failure.message}")
    failed = await runs.last_failed_step(run.id)
    if failed is not None and failed.error:
        lines.append(f"the step that failed: {failed.node} ({failed.stage}): {failed.error}")
    lines.extend(_waiting_review(await runs.pending_review(run.id)))
    return truncate("\n".join(lines), ctx.limits.assistant_item_max_chars)


def _waiting_review(review: Interrupt | None) -> list[str]:
    """What the run asks the user before it goes on, with the answers to choose from."""
    if review is None:
        return []
    lines = [f"a review waits for the user ({review.node}): {one_line(review.prompt)}"]
    options = _labels(list(review.options))
    if options:
        lines.append(f"options: {options}")
    for question in review.questions:
        choices = _labels(question.get("choices"))
        lines.append(
            f"- question: {one_line(str(question.get('prompt', '')))}"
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
    check = BudgetCheck(
        (SqlRunCostReads(ctx.session), SqlReplyCostReads(ctx.session)),
        AccountBudgetLimits(ctx.session),
        default_budget_usd=ctx.default_budget_usd,
        clock=utcnow,
    )
    spent = await check.spent_this_month(ctx.user_id)
    budget = await check.budget_of(ctx.user_id)
    if budget is None:
        return f"spent {spent:.2f} US dollars this month, with no budget set"
    return f"spent {spent:.2f} of {float(budget):.2f} US dollars this month"
