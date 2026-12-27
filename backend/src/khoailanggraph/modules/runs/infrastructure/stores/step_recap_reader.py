"""The recaps of the earlier steps in the database, as the steps of a walk read them, with its
synchronous session."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import or_, select

from khoailanggraph.modules.runs.infrastructure.repositories.run_step_rows import run_step_of_row
from khoailanggraph.modules.runs.infrastructure.stores.run_store import SqlRunStore
from khoailanggraph.modules.runs.infrastructure.tables import RunRow, RunStepRow
from khoailanggraph.modules.workflow import RecapRecord, StepRecaps
from khoailanggraph.shared.ids.random_ids import UUID
from khoailanggraph.shared.kernel.aggregate_ids import RunId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import Select
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.agent_role import AgentRole


class SqlStepRecaps(StepRecaps):
    """The steps that have a recap, read through the session of a walk."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def recaps_of_run(self, run_id: str, roles: Sequence[AgentRole]) -> list[RecapRecord]:
        """See the port."""
        return self._recaps(
            select(RunStepRow)
            .where(
                RunStepRow.run_id == RunId(UUID(run_id)),
                RunStepRow.agent_role.in_(roles),
                RunStepRow.recap_json.is_not(None),
            )
            .order_by(RunStepRow.sequence),
            in_this_run=True,
        )

    def recaps_of_earlier_runs(self, run_id: str, role: AgentRole, runs: int) -> list[RecapRecord]:
        """See the port. A run that retries another from one of its steps reads none of the
        recaps of that step and the steps after it, whose writes were taken back."""
        run = self._session.get(RunRow, RunId(UUID(run_id)))
        if run is None or runs <= 0:
            return []
        query = select(RunStepRow).join(RunRow, RunRow.id == RunStepRow.run_id)
        retried = self._retried_step(run.id)
        if retried is not None:
            query = query.where(
                or_(RunStepRow.run_id != retried.run_id, RunStepRow.sequence < retried.sequence)
            )
        earlier = (
            select(RunRow.id)
            .where(
                RunRow.project_id == run.project_id,
                RunRow.id != run.id,
                RunRow.created_at < run.created_at,
            )
            .order_by(RunRow.created_at.desc())
            .limit(runs)
        )
        return self._recaps(
            query.where(
                RunStepRow.run_id.in_(earlier),
                RunStepRow.agent_role == role,
                RunStepRow.recap_json.is_not(None),
            ).order_by(RunRow.created_at, RunStepRow.sequence),
            in_this_run=False,
        )

    def _retried_step(self, run_id: RunId) -> RunStepRow | None:
        run = SqlRunStore(self._session).current(run_id)
        step_id = None if run is None else SqlRunStore(self._session).retried_step_of(run)
        return None if step_id is None else self._session.get(RunStepRow, step_id)

    def _recaps(self, query: Select[RunStepRow], *, in_this_run: bool) -> list[RecapRecord]:
        steps = [run_step_of_row(row) for row in self._session.scalars(query).all()]
        return [
            RecapRecord(
                step_id=str(step.id),
                agent_role=step.agent_role,
                sequence=step.sequence,
                in_this_run=in_this_run,
                recap=step.recap,
            )
            for step in steps
            if step.agent_role is not None and step.recap is not None
        ]


def run_step_recaps(session: Session) -> StepRecaps:
    """The recaps of the earlier steps, read through the synchronous session of a walk."""
    return SqlStepRecaps(session)
