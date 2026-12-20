"""How a text is cut to the space it has."""

from __future__ import annotations

from khoailanggraph.shared.text import (
    collapse_whitespace,
    find_words,
    shorten,
    tidy_lines,
    truncate,
)


def test_line_breaks_and_repeated_spaces_become_one_space() -> None:
    assert collapse_whitespace("  one\n\n two\tthree ") == "one two three"


def test_tidy_lines_keeps_the_lines_and_their_indentation() -> None:
    assert tidy_lines("\n# Needs  \r\n\n\n\n- fast\n  - very\n") == "# Needs\n\n- fast\n  - very"


def test_words_are_found_across_a_line_break_and_in_another_case() -> None:
    assert (
        find_words("They said: Book a\n  room (now).", "book A room (NOW)") == "Book a room (now)"
    )


def test_words_that_the_text_does_not_have_are_not_found() -> None:
    assert find_words("Book a room.", "book the room") is None
    assert find_words("Book a room.", "  ") is None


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
