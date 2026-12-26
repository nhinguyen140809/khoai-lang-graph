"""The tables of the projects, and the running numbers of the keys of each project."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.projects.domain.project import ProjectStatus
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.user_id import UserId


class ProjectRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "projects"

    id: Mapped[ProjectId] = mapped_column(Uuid(), primary_key=True, default=new_id)
    owner_id: Mapped[UserId] = mapped_column(
        Uuid(), ForeignKey("users.id"), nullable=False, index=True
    )
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        StrEnumType(ProjectStatus), default=ProjectStatus.ACTIVE, nullable=False
    )
    output_language: Mapped[str] = mapped_column(String, default=Language.EN, nullable=False)
    run_config_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    model_overrides_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    initial_message_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


__all__ = [
    "ProjectRow",
]
