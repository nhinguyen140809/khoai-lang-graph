"""What a reader of a long conversation is given: the summary, the tail, and what is due."""

from __future__ import annotations

import pytest

from khoailanggraph.shared.agents.memory import (
    ConversationRules,
    MemoryItem,
    MemorySummaryRecord,
    Summarizer,
    brought_up_to_date,
    conversation_view,
    summarized,
)
from khoailanggraph.shared.agents.tokens import TokenEstimator

# One character a token, so that the sizes read as lengths.
CHARACTERS = TokenEstimator(chars_per_token=1)


def _items(*texts: str) -> list[MemoryItem]:
    return [MemoryItem(f"m{number}", text) for number, text in enumerate(texts, start=1)]


class FakeSummarizer(Summarizer):
    """Writes `answer`, and keeps what it was given."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.given: list[tuple[str | None, list[str]]] = []

    def summarize(self, previous: str | None, items: object) -> str:
        assert isinstance(items, list | tuple)
        self.given.append((previous, [item.source_id for item in items]))
        return self.answer


def _ids(items: object) -> list[str]:
    assert isinstance(items, list | tuple)
    return [item.source_id for item in items]


def test_a_short_conversation_is_read_whole_and_nothing_is_due() -> None:
    view = conversation_view(_items("aa", "bb"), None, ConversationRules(10, 10), CHARACTERS)

    assert (view.summary, _ids(view.recent), view.due) == (None, ["m1", "m2"], ())


def test_the_parts_before_the_tail_are_due_once_they_pass_the_threshold() -> None:
    items = _items("aaaa", "bbbb", "cccc", "dddd")

    view = conversation_view(items, None, ConversationRules(8, 5), CHARACTERS)

    assert _ids(view.recent) == ["m3", "m4"]
    assert _ids(view.due) == ["m1", "m2"]


def test_below_the_threshold_the_parts_before_the_tail_are_still_read() -> None:
    view = conversation_view(
        _items("aaaa", "bbbb", "cccc"), None, ConversationRules(4, 100), CHARACTERS
    )

    assert _ids(view.recent) == ["m1", "m2", "m3"]
    assert view.due == ()


def test_the_newest_part_is_in_the_tail_even_when_it_is_longer() -> None:
    view = conversation_view(_items("aa", "b" * 50), None, ConversationRules(10, 1), CHARACTERS)

    assert _ids(view.recent) == ["m2"]
    assert _ids(view.due) == ["m1"]


def test_only_the_parts_after_the_summary_are_read_or_due() -> None:
    summary = MemorySummaryRecord("m1", "m2", "what was said")

    view = conversation_view(
        _items("aaaa", "bbbb", "cccc", "dddd"), summary, ConversationRules(4, 100), CHARACTERS
    )

    assert view.summary == summary
    assert _ids(view.recent) == ["m3", "m4"]


def test_a_summary_of_parts_that_are_gone_is_ignored() -> None:
    summary = MemorySummaryRecord("x1", "x9", "of another conversation")

    view = conversation_view(_items("aa"), summary, ConversationRules(10, 10), CHARACTERS)

    assert (view.summary, _ids(view.recent)) == (None, ["m1"])


def test_a_new_summary_covers_the_previous_one_and_the_due_parts() -> None:
    previous = MemorySummaryRecord("m1", "m2", "earlier")

    due = [MemoryItem("m3", "c"), MemoryItem("m4", "d")]

    assert summarized(previous, due, "later") == MemorySummaryRecord("m1", "m4", "later")
    assert summarized(None, _items("a", "b"), "first") == MemorySummaryRecord("m1", "m2", "first")


def test_a_summary_of_nothing_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one part"):
        summarized(None, [], "nothing")


@pytest.mark.parametrize("content", ["", "  "])
def test_a_summary_has_some_content(content: str) -> None:
    with pytest.raises(ValueError, match="some content"):
        MemorySummaryRecord("m1", "m1", content)


@pytest.mark.parametrize(("tail", "after"), [(0, 1), (1, 0)])
def test_the_limits_of_a_conversation_are_above_zero(tail: int, after: int) -> None:
    with pytest.raises(ValueError, match="above 0"):
        ConversationRules(tail, after)


def test_the_due_parts_are_added_to_the_previous_summary_in_one_call() -> None:
    items = _items("aaaa", "bbbb", "cccc", "dddd", "eeee")
    previous = MemorySummaryRecord("m1", "m1", "a said")
    view = conversation_view(items, previous, ConversationRules(8, 5), CHARACTERS)
    notes = FakeSummarizer("a, b and c said")

    made = brought_up_to_date(view, notes)

    assert made == MemorySummaryRecord("m1", "m3", "a, b and c said")
    assert notes.given == [("a said", ["m2", "m3"])]


def test_nothing_is_summed_up_before_the_parts_are_due() -> None:
    view = conversation_view(_items("aa", "bb"), None, ConversationRules(10, 10), CHARACTERS)
    notes = FakeSummarizer("said")

    assert brought_up_to_date(view, notes) is None
    assert notes.given == []


def test_an_empty_summary_is_not_kept_and_the_due_parts_are_read_word_for_word() -> None:
    view = conversation_view(
        _items("aaaa", "bbbb", "cccc", "dddd"), None, ConversationRules(8, 5), CHARACTERS
    )

    assert brought_up_to_date(view, FakeSummarizer("  ")) is None
    assert _ids(view.after_summary) == ["m1", "m2", "m3", "m4"]
