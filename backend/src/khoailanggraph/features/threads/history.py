"""The earlier messages of a thread as a model reads them: how many, and how much of each."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.domain.statuses import MessageAuthor

if TYPE_CHECKING:
    from khoailanggraph.features.threads.models import MessageRow

# How many earlier messages a model reads, and how many characters of each.
HISTORY_MESSAGES = 8
HISTORY_LINE_LENGTH = 300


def history_line(row: MessageRow) -> str:
    """One earlier message on one line: who wrote it, then the start of its text."""
    who = (
        MessageAuthor.USER
        if row.author == MessageAuthor.USER
        else f"agent ({row.agent_role or 'workflow'})"
    )
    return f"{who}: {' '.join(row.content.split())[:HISTORY_LINE_LENGTH]}"
