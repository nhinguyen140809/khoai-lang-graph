"""The table of the trace links between the items of a project."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ItemId, ProjectId, RunId
from khoailanggraph.shared.kernel.workflow_kinds import LinkType


class TraceLinkRow(Base):
    """A trace link between two items: of one type, from the later item to the earlier one, made
    while the target had one version."""

    __tablename__ = "trace_links"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[ProjectId] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    link_type: Mapped[LinkType] = mapped_column(String, nullable=False, index=True)
    source_item_id: Mapped[ItemId] = mapped_column(Uuid(), nullable=False, index=True)
    target_item_id: Mapped[ItemId] = mapped_column(Uuid(), nullable=False, index=True)
    target_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True)
    created_by_step_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


__all__ = ["TraceLinkRow"]
