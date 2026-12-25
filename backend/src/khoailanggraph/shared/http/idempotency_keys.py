"""The table of idempotency keys (see `http/idempotency.py` for the rules)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import UserId


class IdempotencyKeyRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "idempotency_keys"

    user_id: Mapped[UserId] = mapped_column(Uuid(), primary_key=True)
    key: Mapped[str] = mapped_column(String, primary_key=True)
    scope: Mapped[str] = mapped_column(String, nullable=False)
    # Hash of the method, the path and the body; null for a key stored before it was kept.
    request_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_json: Mapped[bytes] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
