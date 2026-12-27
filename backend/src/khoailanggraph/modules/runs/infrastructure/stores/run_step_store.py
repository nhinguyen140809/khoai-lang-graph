"""The steps of the runs in the database for a walk: the rows of `run_steps`, read and changed
with the synchronous session of the walk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.runs.application.run_state.run_step_store import RunStepStore
from khoailanggraph.modules.runs.infrastructure.repositories.run_step_rows import (
    run_step_of_row,
    write_step,
)
from khoailanggraph.modules.runs.infrastructure.tables import RunStepRow
from khoailanggraph.shared.database.json_bytes import (
    json_bytes_with_text,
    read_object,
)
from khoailanggraph.shared.kernel.step_status import StepStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class SqlRunStepStore(RunStepStore):
    """The steps of the runs, read and changed through the session of a walk. It holds the row of
    each step it read, so that keeping a step writes to that row without reading it again."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._rows: dict[UUID, RunStepRow] = {}

    def add(self, step: RunStep) -> None:
        """See the port."""
        row = RunStepRow(
            id=step.id,
            run_id=step.run_id,
            sequence=step.sequence,
            node=step.node,
            agent_role=step.agent_role,
            stage=step.stage,
            status=step.status,
            iteration=step.iteration,
            subject_item_id=step.subject_item_id,
            started_at=step.started_at,
            step_seq=step.step_seq,
        )
        write_step(row, step)
        self._session.add(row)
        self._session.flush()
        self._rows[step.id] = row

    def by_id(self, step_id: UUID) -> RunStep | None:
        """See the port."""
        row = self._row(step_id)
        return None if row is None else run_step_of_row(row)

    def save(self, step: RunStep) -> None:
        """See the port."""
        row = self._row(step.id)
        if row is None:
            msg = "the step to keep is not stored"
            raise ValueError(msg)
        write_step(row, step)

    def running_steps_of_run(self, run_id: RunId) -> list[RunStep]:
        """See the port."""
        return self._steps(
            select(RunStepRow).where(
                RunStepRow.run_id == run_id, RunStepRow.status == StepStatus.RUNNING
            )
        )

    def steps_of_run(self, run_id: RunId) -> list[RunStep]:
        """See the port."""
        return self._steps(
            select(RunStepRow).where(RunStepRow.run_id == run_id).order_by(RunStepRow.sequence)
        )

    def last_step_after(self, run_id: RunId, sequence: int) -> RunStep | None:
        """See the port."""
        return self._first(
            select(RunStepRow)
            .where(RunStepRow.run_id == run_id, RunStepRow.sequence > sequence)
            .order_by(RunStepRow.sequence.desc())
            .limit(1)
        )

    def last_step_with_state(self, run_id: RunId, *, before: int | None = None) -> RunStep | None:
        """See the port."""
        query = select(RunStepRow).where(
            RunStepRow.run_id == run_id, RunStepRow.state_json.is_not(None)
        )
        if before is not None:
            query = query.where(RunStepRow.sequence < before)
        return self._first(query.order_by(RunStepRow.sequence.desc()).limit(1))

    def step_ids_from(self, run_id: RunId, sequence: int) -> set[UUID]:
        """See the port."""
        return set(
            self._session.scalars(
                select(RunStepRow.id).where(
                    RunStepRow.run_id == run_id, RunStepRow.sequence >= sequence
                )
            )
        )

    def keep_state(
        self,
        step_id: UUID,
        state: Mapping[str, object] | None,
        update: Mapping[str, object] | None = None,
    ) -> None:
        """See the port."""
        row = self._row(step_id)
        if row is None:
            msg = "the step to keep a state of is not stored"
            raise ValueError(msg)
        row.state_json = None if state is None else json_bytes_with_text(state)
        if state is None or update is not None:
            row.state_update_json = None if update is None else json_bytes_with_text(update)

    def state_of(self, step_id: UUID) -> dict[str, object] | None:
        """See the port."""
        row = self._row(step_id)
        if row is None or row.state_json is None:
            return None
        return dict(read_object(row.state_json))

    def succeeded_update(self, run_id: RunId, step_seq: int) -> dict[str, object] | None:
        """See the port."""
        saved = self._session.scalar(
            select(RunStepRow.state_update_json).where(
                RunStepRow.run_id == run_id,
                RunStepRow.step_seq == step_seq,
                RunStepRow.status == StepStatus.SUCCEEDED,
            )
        )
        return None if saved is None else dict(read_object(saved))

    def _row(self, step_id: UUID) -> RunStepRow | None:
        row = self._rows.get(step_id)
        # A row that a rollback took out of the session is read again, if it was ever committed.
        if row is None or row not in self._session:
            row = self._session.get(RunStepRow, step_id)
        if row is not None:
            self._rows[step_id] = row
        return row

    def _steps(self, query: Select[RunStepRow]) -> list[RunStep]:
        rows = self._session.scalars(query).all()
        self._rows.update({row.id: row for row in rows})
        return [run_step_of_row(row) for row in rows]

    def _first(self, query: Select[RunStepRow]) -> RunStep | None:
        steps = self._steps(query)
        return steps[0] if steps else None


def run_step_store(session: Session) -> RunStepStore:
    """The steps of the runs, read and changed through the synchronous session of a walk."""
    return SqlRunStepStore(session)
