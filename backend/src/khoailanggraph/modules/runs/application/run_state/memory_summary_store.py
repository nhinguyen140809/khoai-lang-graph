"""What a walk of a run needs of the summaries of long conversations: the latest one of a
conversation, and a place for a new one. A walk works in the one synchronous transaction it holds,
so a summary that a step makes is saved with the writes of the step."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.memory_summary import MemoryScope, MemorySummary


class MemorySummaryReader(Protocol):
    """The summaries, read in the transaction of the caller."""

    def latest(self, scope: MemoryScope) -> MemorySummary | None:
        """The summary of the conversation that covers its newest parts; None when there is
        none."""
        ...


class MemorySummaryStore(MemorySummaryReader, Protocol):
    """The summaries, read and added in the transaction of the caller."""

    def add(self, summary: MemorySummary) -> None:
        """Keep a new summary. A summary of the same parts of the same conversation is kept once:
        the second one changes nothing."""
        ...

    def forget_created_in(self, step_ids: Collection[UUID]) -> None:
        """Delete the summaries that the steps made, when the steps are taken back."""
        ...
