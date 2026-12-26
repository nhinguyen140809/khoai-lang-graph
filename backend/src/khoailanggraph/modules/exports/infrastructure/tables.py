"""The table of the exports of a project: a file made from its documents, for download."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.exports.domain.export import ExportFormat, ExportStatus
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.user_id import UserId


class ExportRow(Base):
    """An export, with the versions of the artifacts it holds as a JSON list."""

    __tablename__ = "exports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[ProjectId] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    requested_by: Mapped[UserId] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    template: Mapped[str] = mapped_column(String, nullable=False)
    format: Mapped[ExportFormat] = mapped_column(StrEnumType(ExportFormat), nullable=False)
    status: Mapped[ExportStatus] = mapped_column(
        StrEnumType(ExportStatus), default=ExportStatus.PENDING, nullable=False
    )
    included_artifacts_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    file_name: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


__all__ = ["ExportRow"]
