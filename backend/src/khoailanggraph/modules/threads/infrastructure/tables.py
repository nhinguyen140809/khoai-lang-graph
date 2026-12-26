"""The tables of the threads and of their messages."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.threads.domain.message import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.domain.thread import ThreadStage, ThreadStatus
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId
from khoailanggraph.shared.time.system_clock import utcnow


class ThreadRow(Base):
    """A thread of a project."""

    __tablename__ = "threads"

    id: Mapped[ThreadId] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[ProjectId] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ThreadStatus] = mapped_column(
        StrEnumType(ThreadStatus), default=ThreadStatus.ACTIVE, nullable=False
    )
    current_stage: Mapped[ThreadStage | None] = mapped_column(String, nullable=True)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MessageRow(Base):
    """A message of a thread, of the user or of an agent, with its place in the thread."""

    __tablename__ = "messages"
    __table_args__ = (
        # The sequence is the place of a message in its thread: two messages never share one.
        Index("uq_messages_thread_sequence", "thread_id", "sequence", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    thread_id: Mapped[ThreadId] = mapped_column(
        Uuid(), ForeignKey("threads.id"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True, index=True)
    author: Mapped[MessageAuthor] = mapped_column(StrEnumType(MessageAuthor), nullable=False)
    agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    delivery: Mapped[MessageDelivery | None] = mapped_column(
        StrEnumType(MessageDelivery), nullable=True, index=True
    )
    delivered_in_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    artifact_refs_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    item_refs_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    # The commands that an answer of the assistant asks the client to run once.
    commands_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


__all__ = [
    "MessageRow",
    "ThreadRow",
]
