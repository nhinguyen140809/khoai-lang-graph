"""What the runs of the users cost, as the usage reads it: each step of a run is a use of models,
and a budget counts a run in the month that it was created in."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.model_access import usage_of
from khoailanggraph.modules.runs.infrastructure.tables import RunRow, RunStepRow
from khoailanggraph.modules.runs.infrastructure.usage import runs_of_user_in, total_usage
from khoailanggraph.modules.usage import CostReads, CostRecord, UsageTotals
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import UserId


class SqlRunCostReads(CostReads):
    """What the steps and the runs of the users cost, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def records_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostRecord]:
        """The steps of the runs of the user that started in the period."""
        rows = await self._db.execute(
            select(RunStepRow, RunRow.project_id)
            .join(RunRow, RunRow.id == RunStepRow.run_id)
            .where(
                RunRow.started_by == user_id,
                RunStepRow.started_at >= start.replace(tzinfo=None),
                RunStepRow.started_at < end.replace(tzinfo=None),
            )
        )
        return [
            CostRecord(
                occurred_at=step.started_at,
                project_id=project_id,
                agent_role=None if step.agent_role is None else AgentRole(step.agent_role),
                model_id=None if step.model_id is None else ModelId(step.model_id),
                usage=UsageTotals(**usage_of(step.usage_json)),
            )
            for step, project_id in rows.all()
        ]

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the runs that the user created in the period cost."""
        runs = await self._db.scalars(runs_of_user_in(user_id, start, end))
        return total_usage(list(runs))["cost_usd"]
