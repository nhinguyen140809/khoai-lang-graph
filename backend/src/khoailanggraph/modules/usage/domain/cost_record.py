"""One use of models that a user paid for, as the usage of a month counts it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from khoailanggraph.modules.usage.domain.usage_totals import UsageTotals
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.model_id import ModelId


@dataclass(frozen=True, slots=True, kw_only=True)
class CostRecord:
    """What one use of models cost: when it happened, in which project, for which agent role and
    with which model; the role and the model are None when the use names none."""

    occurred_at: datetime
    project_id: ProjectId
    agent_role: AgentRole | None
    model_id: ModelId | None
    usage: UsageTotals
