"""The table of the jobs that wait or are being done."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import NewType

from sqlalchemy import DateTime, Index, Integer, LargeBinary, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.time.system_clock import utcnow

# What a job does. The kinds are named by the code that handles them, not here.
JobKind = NewType("JobKind", str)


class JobStatus(StrEnum):
    """Where a job is. A job that was done has no row any more."""

    QUEUED = "queued"
    RUNNING = "running"
    # Given up after too many failures; the row stays with its last error.
    FAILED = "failed"


class JobRow(Base):
    """One job. Its state is apart from the state of what it works on."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_available_at", "status", "available_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    kind: Mapped[JobKind] = mapped_column(String, nullable=False)
    payload_json: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        StrEnumType(JobStatus), default=JobStatus.QUEUED, nullable=False
    )
    # Goes up by one at each claim and never down, so it tells the owner of now from a former one.
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # The attempts that ended without a result: the handler raised, or its worker went silent.
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
