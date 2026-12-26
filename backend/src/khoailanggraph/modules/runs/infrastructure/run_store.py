"""The runs in the database for a walk: the rows of `runs`, read and changed with the synchronous
session of the walk."""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.model_access import zero_usage
from khoailanggraph.modules.runs.application.run_store import RunStore
from khoailanggraph.modules.runs.domain.run import (
    NewRun,
    Run,
    RunFailure,
    UnfinishedRunExistsError,
)
from khoailanggraph.modules.runs.infrastructure import config as run_config
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.runs.infrastructure.locking import lock_run
from khoailanggraph.modules.runs.infrastructure.repositories import run_of_row
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow, RunRow, RunStepRow
from khoailanggraph.modules.runs.infrastructure.usage import spent_beside
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.workflow import StageName
    from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId

# The statuses of a run that a walker takes or has taken.
_WALKED = (RunStatus.QUEUED, RunStatus.RUNNING)
# The fields of a run that a walk changes and that its row keeps in a column of the same name; the
# failure and the usage of the run are kept in columns of their own.
_SAME_NAME_COLUMNS = (
    "status",
    "current_stage",
    "iteration_count",
    "step_count",
    "last_event_id",
    "started_at",
    "finished_at",
    "updated_at",
)


class SqlRunStore(RunStore):
    """The runs, read and changed through the session of a walk.

    It keeps each run as it read it, and `save` writes only the fields that differ from that copy:
    a field that the walk did not change keeps what another transaction committed meanwhile."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._as_read: dict[RunId, Run] = {}

    def locked(self, run_id: RunId) -> Run | None:
        """See the port."""
        row = lock_run(self._session, run_id)
        return None if row is None else self._read(row)

    def current(self, run_id: RunId) -> Run | None:
        """See the port."""
        row = self._session.get(RunRow, run_id, populate_existing=True)
        return None if row is None else self._read(row)

    def status_now(self, run_id: RunId) -> RunStatus | None:
        """See the port."""
        row = self._session.get(RunRow, run_id)
        if row is None:
            return None
        self._session.refresh(row, attribute_names=["status"])
        return row.status

    def unfinished_of_thread(self, thread_id: ThreadId, workflow_name: str) -> Run | None:
        """See the port."""
        row = self._session.scalar(service.unfinished_run(thread_id, workflow_name))
        return None if row is None else self._read(row)

    def walked_runs(self) -> list[Run]:
        """See the port."""
        rows = self._session.scalars(select(RunRow).where(RunRow.status.in_(_WALKED)))
        return [self._read(row) for row in rows]

    def save(self, run: Run) -> None:
        """See the port."""
        as_read = self._as_read.get(run.id)
        columns = [
            column
            for column in _SAME_NAME_COLUMNS
            if as_read is None or getattr(as_read, column) != getattr(run, column)
        ]
        failure_changed = as_read is None or as_read.failure != run.failure
        usage_changed = as_read is None or as_read.usage != run.usage
        if columns or failure_changed or usage_changed:
            row = self._session.get_one(RunRow, run.id)
            for column in columns:
                setattr(row, column, getattr(run, column))
            if failure_changed:
                _write_failure(row, run.failure)
            if usage_changed:
                row.usage_json = json_bytes(dict(run.usage))
        self._as_read[run.id] = replace(run)

    def start(self, new_run: NewRun) -> Run:
        """See the port."""
        try:
            row = service.create_run_sync(
                self._session,
                new_run.thread_id,
                lambda number: RunRow(
                    id=new_run.id,
                    thread_id=new_run.thread_id,
                    project_id=new_run.project_id,
                    number=number,
                    started_by=new_run.started_by,
                    workflow_name=new_run.workflow_name,
                    workflow_version=new_run.workflow_version,
                    status=RunStatus.QUEUED,
                    current_stage=new_run.current_stage,
                    run_config_json=json_bytes(dict(new_run.config)),
                    usage_json=json_bytes(zero_usage()),
                    retry_of_run_id=new_run.retry_of_run_id,
                    input_json=json_bytes(run_config.run_input_of(new_run)),
                ),
            )
        except service.RunConflictError as conflict:
            raise UnfinishedRunExistsError(self._read(conflict.existing)) from conflict
        return self._read(row)

    def discard(self, run_id: RunId) -> None:
        """See the port."""
        self._session.execute(delete(RunEventRow).where(RunEventRow.run_id == run_id))
        self._session.execute(delete(RunStepRow).where(RunStepRow.run_id == run_id))
        row = self._session.get(RunRow, run_id)
        if row is not None:
            self._session.delete(row)
        self._session.flush()
        self._as_read.pop(run_id, None)

    def retried_step_of(self, run: Run) -> UUID | None:  # noqa: PLR6301 - the method of a port
        """See the port."""
        return run_config.RunInput.model_validate(dict(run.run_input)).retry_from_step_id

    def follow_up_of(  # noqa: PLR6301 - the method of a port
        self, run: Run, new_run_id: RunId, stage: StageName
    ) -> NewRun:
        """See the port."""
        choices = run_config.choices_from_input(run.run_input)
        return NewRun(
            id=new_run_id,
            thread_id=run.thread_id,
            project_id=run.project_id,
            started_by=run.started_by,
            workflow_name=run.workflow_name,
            workflow_version=run.workflow_version,
            current_stage=stage,
            config=MappingProxyType(dict(run.config)),
            retry_of_run_id=None,
            retry_from_step_id=None,
            chosen_settings=run_config.choices_input(choices),
        )

    def spent_this_month_beside(self, run: Run) -> float:
        """See the port."""
        return spent_beside(self._session, self._session.get_one(RunRow, run.id))

    def _read(self, row: RunRow) -> Run:
        run = run_of_row(row)
        self._as_read[run.id] = replace(run)
        return run


def _write_failure(row: RunRow, failure: RunFailure | None) -> None:
    row.error_code = None if failure is None else failure.code
    row.error_message = None if failure is None else failure.message
    row.error_stage = None if failure is None else failure.stage


def run_store(session: Session) -> RunStore:
    """The runs, read and changed through the synchronous session of a walk."""
    return SqlRunStore(session)
