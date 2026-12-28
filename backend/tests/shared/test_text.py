"""How a text is cut to the space it has."""

from __future__ import annotations

import pytest

from khoailanggraph.shared.texts.plain_text import (
    collapse_whitespace,
    comparable_text,
    find_words,
    nearest_sentence,
    page_of,
    shorten,
    shorten_to_sentence,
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


@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("It fits.", "It fits."),
        ("I book a room. Then I wait for hours.", "I book a room."),
        ("Yes. I wait for hours in the hall", "Yes. I wait for..."),
    ],
    ids=["short enough", "a sentence fits", "only a very short sentence fits"],
)
def test_a_long_text_is_cut_after_a_sentence_or_a_word(text: str, short: str) -> None:
    assert shorten_to_sentence(text, 20) == short


def test_comparable_text_leaves_out_case_and_spacing() -> None:
    assert comparable_text("  Small   Business\nOwners ") == comparable_text(
        "small business owners"
    )


def test_the_nearest_sentence_is_the_one_most_like_the_words_on_one_line() -> None:
    text = "Rooms are free at noon.\nStudents wait for a\nroom every morning! Staff do not."

    assert nearest_sentence(text, "students wait for rooms each morning") == (
        "Students wait for a room every morning!"
    )
    assert nearest_sentence("  ", "anything") is None


def test_a_page_ends_after_a_whole_word_unless_the_text_ends_first() -> None:
    text = "one two three four"

    assert page_of(text, 0, 10) == "one two "
    assert page_of(text, 8, 10) == "three four"
    assert page_of("abcdefghijkl", 0, 5) == "abcde"
