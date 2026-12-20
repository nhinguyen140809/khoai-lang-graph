"""How a text is cut to the space it has."""

from __future__ import annotations

from khoailanggraph.shared.text import collapse_whitespace, shorten, truncate


def test_line_breaks_and_repeated_spaces_become_one_space() -> None:
    assert collapse_whitespace("  one\n\n two\tthree ") == "one two three"


def test_a_text_that_fits_is_not_truncated() -> None:
    assert truncate("one\ntwo", 7) == "one\ntwo"


def test_a_truncated_text_says_so_and_keeps_its_lines() -> None:
    assert truncate("one\ntwo three", 8) == "one\ntwo..."


def test_a_text_that_fits_is_not_shortened() -> None:
    assert shorten("I am  comparing.", 20) == "I am comparing."


def test_a_shortened_text_ends_after_a_whole_word_and_stays_within_the_limit() -> None:
    assert shorten("word " * 100, 20) == "word word word..."


def test_one_very_long_word_is_cut_inside_the_word() -> None:
    assert shorten("a" * 50, 10) == "aaaaaaa..."
