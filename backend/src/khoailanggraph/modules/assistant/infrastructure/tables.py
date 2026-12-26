"""The assistant's own bookkeeping: each message that it handed on to the workflow.

One row per message keeps the kind of the decision and the model. What the message cost is kept in
the ledger of the usage; the copy in `usage_json` is no longer read.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ProjectId, ThreadId, UserId


class ReplyCostRow(Base):
    """One message the assistant looked at: its kind, the model, and what the call cost."""

    __tablename__ = "assistant_turns"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    user_id: Mapped[UserId] = mapped_column(
        Uuid(), ForeignKey("users.id"), nullable=False, index=True
    )
    project_id: Mapped[ProjectId] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    thread_id: Mapped[ThreadId] = mapped_column(
        Uuid(), ForeignKey("threads.id"), nullable=False, index=True
    )
    kind: Mapped[DecisionKind] = mapped_column(StrEnumType(DecisionKind), nullable=False)
    model_id: Mapped[str] = mapped_column(String, nullable=False)
    usage_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
