"""What a reader of a long conversation is given of it: a summary of the older part, and the newest
part word for word.

The parts of a conversation (messages, turns of an interview, recaps of steps) are never deleted;
a summary covers a run of them, from its first to its last source, and can be made again from them.
A summary grows by one call at a time: the previous summary and the parts after it. Which parts
there are, who writes the summary and where it is kept are the caller's: this module only chooses.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.agents.tokens import TokenEstimator


@dataclass(frozen=True)
class MemoryItem:
    """One part of a conversation, oldest first: its id and its text as the reader reads it."""

    source_id: str
    text: str


@dataclass(frozen=True)
class MemorySummaryRecord:
    """A summary of the parts from `first_source_id` to `last_source_id`, both included."""

    first_source_id: str
    last_source_id: str
    content: str

    def __post_init__(self) -> None:
        if not self.content.strip():
            msg = "a summary has some content"
            raise ValueError(msg)


@dataclass(frozen=True)
class ConversationRules:
    """How much a reader reads word for word, in estimated tokens.

    `tail_tokens` is the newest part that is always read word for word. `summarize_after_tokens`
    is how long the part between the summary and the tail may grow before it is summarized."""

    tail_tokens: int
    summarize_after_tokens: int

    def __post_init__(self) -> None:
        if self.tail_tokens <= 0 or self.summarize_after_tokens <= 0:
            msg = "the limits of a conversation are above 0 tokens"
            raise ValueError(msg)


@dataclass(frozen=True)
class ConversationView:
    """What a reader is given: the summary, the parts it reads word for word, and the parts that
    are due to be added to the summary now (none when they are not due yet, in which case they are
    among the parts read word for word)."""

    summary: MemorySummaryRecord | None
    recent: Sequence[MemoryItem]
    due: Sequence[MemoryItem]

    @property
    def after_summary(self) -> list[MemoryItem]:
        """Every part after the summary, which a reader that does not make the summary reads word
        for word."""
        return [*self.due, *self.recent]


class Summarizer(Protocol):
    """Writes the summary of a conversation."""

    def summarize(self, previous: str | None, items: Sequence[MemoryItem]) -> str:
        """The summary of `items` added to the `previous` one, or of `items` alone."""
        ...


def conversation_view(
    items: Sequence[MemoryItem],
    summary: MemorySummaryRecord | None,
    rules: ConversationRules,
    estimator: TokenEstimator,
) -> ConversationView:
    """Split the parts after the summary into the tail, which always fits `tail_tokens` (the newest
    part alone when it does not) and is never cut inside a part, and the parts before it, which are
    due once they take more than `summarize_after_tokens`. A summary that covers none of `items`
    is ignored, as its parts are gone."""
    after = _after(items, summary)
    if after is None:
        summary, after = None, list(items)
    return view_after_summary(after, summary, rules, estimator)


def view_after_summary(
    after: Sequence[MemoryItem],
    summary: MemorySummaryRecord | None,
    rules: ConversationRules,
    estimator: TokenEstimator,
) -> ConversationView:
    """As `conversation_view`, for a reader that reads only the parts `after` the summary."""
    tail_start = _tail_start(after, rules.tail_tokens, estimator)
    middle = after[:tail_start]
    if sum(estimator.tokens_in(item.text) for item in middle) > rules.summarize_after_tokens:
        return ConversationView(summary, after[tail_start:], middle)
    return ConversationView(summary, list(after), ())


def brought_up_to_date(
    view: ConversationView, summarizer: Summarizer
) -> MemorySummaryRecord | None:
    """The summary of `view` with its due parts added; None when no part is due, or when the
    summarizer wrote nothing, in which case the reader reads them word for word."""
    if not view.due:
        return None
    previous = view.summary
    content = summarizer.summarize(None if previous is None else previous.content, view.due)
    if not content.strip():
        return None
    return summarized(previous, view.due, content)


def summarized(
    previous: MemorySummaryRecord | None, due: Sequence[MemoryItem], content: str
) -> MemorySummaryRecord:
    """The summary that covers the parts of `previous` and then `due`."""
    if not due:
        msg = "a summary covers at least one part"
        raise ValueError(msg)
    first = due[0].source_id if previous is None else previous.first_source_id
    return MemorySummaryRecord(first, due[-1].source_id, content)


def _after(
    items: Sequence[MemoryItem], summary: MemorySummaryRecord | None
) -> list[MemoryItem] | None:
    """The parts after the last one of the summary; None when the summary covers none of them."""
    if summary is None:
        return list(items)
    ids = [item.source_id for item in items]
    if summary.last_source_id not in ids:
        return None
    return list(items[ids.index(summary.last_source_id) + 1 :])


def _tail_start(items: Sequence[MemoryItem], tail_tokens: int, estimator: TokenEstimator) -> int:
    """Where the tail starts: the newest parts that fit, and at least the newest one."""
    used = 0
    for index in range(len(items) - 1, -1, -1):
        used += estimator.tokens_in(items[index].text)
        if used > tail_tokens and index < len(items) - 1:
            return index + 1
    return 0
