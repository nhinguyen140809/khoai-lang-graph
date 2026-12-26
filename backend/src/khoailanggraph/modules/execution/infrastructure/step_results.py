"""What the walk of a run does with the results of a step when the step ends."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.change_sets import run_unit_of_work
from khoailanggraph.modules.runs.infrastructure.tables import DirectiveRow
from khoailanggraph.shared.random_ids import UUID

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.execution.infrastructure.journal import RunJournal
    from khoailanggraph.modules.execution.infrastructure.tracing import WalkTrace
    from khoailanggraph.modules.workflow import StepResult


def save_results(
    session: Session, results: Sequence[StepResult], journal: RunJournal, trace: WalkTrace
) -> None:
    """A step succeeded: save what it wrote, post its reports, and record that it received its
    directives, so that no later step of its node receives them as new."""
    for result in results:
        trace.save(result.changes.changes)
        run_unit_of_work(session).save(result.changes, journal)
        for report in result.reports:
            journal.add_report(report)
        for directive_id in result.directives:
            directive = session.get(DirectiveRow, UUID(directive_id))
            if directive is not None and directive.consumed_by_step_id is None:
                directive.consumed_by_step_id = journal.step_id


def forget_results(results: list[StepResult]) -> None:
    """Forget the results of a step that ended: what was not saved leaves the project as it was."""
    for result in results:
        result.changes.clear()
    results.clear()
