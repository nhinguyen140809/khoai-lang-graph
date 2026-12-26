"""What the replies of the assistant cost the users, as the usage reads it: the assistant decides
about a message before any run exists, so no step of a run holds what it cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.assistant.infrastructure.tables import ReplyCostRow
from khoailanggraph.modules.model_access import usage_of
from khoailanggraph.modules.usage import CostReads, CostRecord, UsageTotals
from khoailanggraph.modules.workflow import ASSISTANT_ROLE
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import UserId


class SqlReplyCostReads(CostReads):
    """What the replies of the assistant cost the users, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def records_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostRecord]:
        """The messages that the assistant replied to for the user in the period."""
        costs = await self._db.scalars(_reply_costs_of_user_in(user_id, start, end))
        return [
            CostRecord(
                occurred_at=cost.created_at,
                project_id=cost.project_id,
                agent_role=ASSISTANT_ROLE,
                model_id=ModelId(cost.model_id),
                usage=UsageTotals(**usage_of(cost.usage_json)),
            )
            for cost in costs
        ]

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """What the replies of the assistant to the user cost in the period."""
        costs = await self._db.scalars(_reply_costs_of_user_in(user_id, start, end))
        return sum(usage_of(cost.usage_json)["cost_usd"] for cost in costs)


def _reply_costs_of_user_in(
    user_id: UserId, start: datetime, end: datetime
) -> Select[ReplyCostRow]:
    return select(ReplyCostRow).where(
        ReplyCostRow.user_id == user_id,
        ReplyCostRow.created_at >= start.replace(tzinfo=None),
        ReplyCostRow.created_at < end.replace(tzinfo=None),
    )
