"""The earlier messages of a thread as a model reads them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.threads.domain.message import MessageAuthor
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow

if TYPE_CHECKING:
    from sqlalchemy import Select

    from khoailanggraph.shared.types.aggregate_ids import ThreadId


def latest_messages(thread_id: ThreadId, count: int) -> Select[MessageRow]:
    """The last messages of a thread, the newest first."""
    return (
        select(MessageRow)
        .where(MessageRow.thread_id == thread_id)
        .order_by(MessageRow.sequence.desc())
        .limit(count)
    )


def history_line(row: MessageRow, max_chars: int) -> str:
    """One earlier message on one line: who wrote it, then the start of its text."""
    who = (
        MessageAuthor.USER
        if row.author == MessageAuthor.USER
        else f"agent ({row.agent_role or 'workflow'})"
    )
    return f"{who}: {' '.join(row.content.split())[:max_chars]}"
