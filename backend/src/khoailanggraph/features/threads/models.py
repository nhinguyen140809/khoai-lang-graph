"""Threads and messages (dbml conversation group)."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy reads the annotation at run time
from datetime import datetime  # noqa: TC003 - the mapped columns read it at runtime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.domain.statuses import MessageAuthor, MessageDelivery, ThreadStatus
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.db import Base, StrEnumType
from khoailanggraph.platform.ids import new_id


class ThreadRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "threads"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ThreadStatus] = mapped_column(
        StrEnumType(ThreadStatus), default=ThreadStatus.ACTIVE, nullable=False
    )
    current_stage: Mapped[str | None] = mapped_column(String, nullable=True)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MessageRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "messages"
    __table_args__ = (
        # The sequence is the place of a message in its thread: two messages never share one.
        Index("uq_messages_thread_sequence", "thread_id", "sequence", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("threads.id"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    author: Mapped[MessageAuthor] = mapped_column(StrEnumType(MessageAuthor), nullable=False)
    agent_role: Mapped[str | None] = mapped_column(String, nullable=True)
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
