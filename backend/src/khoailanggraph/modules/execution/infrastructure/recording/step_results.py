"""Where the walk of a run keeps the results of a step that succeeded."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.walk.ports import (
    ChangeSetStore,
    StepResultStore,
    WalkTransaction,
)
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.runs.adapters import run_directive_sink

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.execution.infrastructure.recording.journal import SqlRunJournal
    from khoailanggraph.modules.execution.infrastructure.recording.tracing import SpanWalkTrace
    from khoailanggraph.modules.workflow import StepResult


class SqlStepResultStore(StepResultStore):
    """The results of a step, saved in the transaction of the walk and told in its journal."""

    def __init__(
        self, session: Session, journal: SqlRunJournal, trace: SpanWalkTrace, workflow_version: int
    ) -> None:
        self._session = session
        self._workflow_version = workflow_version
        self._journal = journal
        self._trace = trace

    def save(self, results: Sequence[StepResult]) -> None:
        """Save what the step wrote, post its reports, and record that it received its
        directives."""
        for result in results:
            self._trace.save(result.changes.changes)
            run_unit_of_work(self._session, self._workflow_version).save(
                result.changes, self._journal
            )
            for report in result.reports:
                self._journal.add_report(report)
            run_directive_sink(self._session).mark_received(
                result.directives, self._journal.step_id
            )


class SessionWalkTransaction(WalkTransaction):
    """The session of a walk, committed as one transaction."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def commit(self) -> None:
        """Commit what the walk wrote until now."""
        self.session.commit()


class SqlChangeSetStore(ChangeSetStore):
    """The changes of a walk, saved in its session and credited by its journal."""

    def __init__(self, session: Session, journal: SqlRunJournal, workflow_version: int) -> None:
        self._session = session
        self._journal = journal
        self._workflow_version = workflow_version

    def save(self, changes: ChangeSet) -> None:
        """Save the changes, credited as the journal of the walk says."""
        run_unit_of_work(self._session, self._workflow_version).save(changes, self._journal)
