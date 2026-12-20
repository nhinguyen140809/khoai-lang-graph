"""The table of idempotency keys (see `api/idempotency.py` for the rules)."""

from __future__ import annotations

import uuid  # noqa: TC003 - the mapped columns read it at runtime
from datetime import datetime  # noqa: TC003 - the mapped columns read it at runtime

from sqlalchemy import DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.db import Base


class IdempotencyKeyRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "idempotency_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    key: Mapped[str] = mapped_column(String, primary_key=True)
    scope: Mapped[str] = mapped_column(String, nullable=False)
    # Hash of the method, the path and the body; null for a key stored before it was kept.
    request_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_json: Mapped[bytes] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
