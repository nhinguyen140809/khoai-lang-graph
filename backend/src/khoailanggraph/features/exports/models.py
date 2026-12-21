"""The exports of a project: a file generated from its documents, for download."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy reads the annotation at run time
from datetime import datetime  # noqa: TC003 - the mapped columns read it at runtime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.domain.statuses import ExportStatus
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.db import Base, StrEnumType
from khoailanggraph.platform.ids import new_id


class ExportRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "exports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    template: Mapped[str] = mapped_column(String, nullable=False)
    format: Mapped[str] = mapped_column(String, nullable=False)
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
