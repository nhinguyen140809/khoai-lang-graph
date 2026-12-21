"""Projects and their key counters (dbml workspace group)."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy reads the annotation at run time
from datetime import datetime  # noqa: TC003 - the mapped columns read it at runtime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.domain.statuses import ProjectStatus
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.db import Base, StrEnumType
from khoailanggraph.platform.ids import new_id


class ProjectRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id"), nullable=False, index=True
    )
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        StrEnumType(ProjectStatus), default=ProjectStatus.ACTIVE, nullable=False
    )
    output_language: Mapped[str] = mapped_column(String, default="en", nullable=False)
    run_config_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    model_overrides_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    initial_message_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ProjectKeyCounterRow(Base):
    """The running numbers of every key prefix, unique per project (§2.3)."""

    __tablename__ = "project_key_counters"

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("projects.id"), primary_key=True
    )
    prefix: Mapped[str] = mapped_column(String, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


__all__ = [
    "ProjectKeyCounterRow",
    "ProjectRow",
]
