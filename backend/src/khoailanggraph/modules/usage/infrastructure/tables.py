"""The table of the ledger of the costs. It holds the ids of users and projects without foreign
keys: a cost stays counted when its project or the account goes."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.usage.domain.cost_source import CostSource
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import ProjectId, UserId


class CostEntryRow(Base):
    """One cost of a user, written once."""

    __tablename__ = "cost_entries"
    __table_args__ = (
        # The spend of a user in a period, and the costs of a source.
        Index("ix_cost_entries_user_occurred", "user_id", "occurred_at"),
        Index("ix_cost_entries_source", "source", "source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    user_id: Mapped[UserId] = mapped_column(Uuid(), nullable=False)
    project_id: Mapped[ProjectId] = mapped_column(Uuid(), nullable=False)
    source: Mapped[CostSource] = mapped_column(StrEnumType(CostSource), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    model_id: Mapped[str | None] = mapped_column(String, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
