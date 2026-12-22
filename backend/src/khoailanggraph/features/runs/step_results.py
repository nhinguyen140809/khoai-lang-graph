"""What the walk of a run does with the results of a step when the step ends."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.artifacts import save_changes

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.agents.requirements_engineering import StepResult
    from khoailanggraph.features.runs.journal import RunJournal
    from khoailanggraph.features.runs.tracing import WalkTrace


def save_results(
    session: Session, results: Sequence[StepResult], journal: RunJournal, trace: WalkTrace
) -> None:
    """A step succeeded: save what it wrote and post its reports."""
    for result in results:
        trace.save(result.changes.changes)
        save_changes(session, result.changes, journal)
        for report in result.reports:
            journal.add_report(report)


def forget_results(results: list[StepResult]) -> None:
    """Forget the results of a step that ended: what was not saved leaves the project as it was."""
    for result in results:
        result.changes.clear()
    results.clear()
