"""One line of the ledger of costs: what some calls of models cost a user."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.usage.domain.cost.cost_source import CostSource
    from khoailanggraph.modules.usage.domain.cost.usage_totals import UsageTotals
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class CostEntry:
    """What some calls of models cost a user, kept once and never changed: in which project, for
    what source, for which agent role and with which model, and when the calls ended. The role
    and the model are None when the source names none."""

    user_id: UserId
    project_id: ProjectId
    source: CostSource
    source_id: UUID
    agent_role: AgentRole | None
    model_id: ModelId | None
    usage: UsageTotals
    occurred_at: datetime
