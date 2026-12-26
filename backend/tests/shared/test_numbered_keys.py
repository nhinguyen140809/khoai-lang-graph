"""Keys that end in a running number, whatever they number."""

from __future__ import annotations

import pytest

from khoailanggraph.shared.ids.numbered_keys import (
    nested_key,
    nested_number,
    numbered_key,
    numbered_keys_in,
)


@pytest.mark.parametrize(
    ("number", "expected"), [(1, "ABC-001"), (999, "ABC-999"), (1000, "ABC-1000")]
)
def test_a_number_is_filled_up_and_never_cut(number: int, expected: str) -> None:
    assert numbered_key("ABC", number) == expected


def test_the_number_inside_another_key_is_read_again() -> None:
    assert nested_key("ABC-001", 12) == "ABC-001#12"
    assert nested_number("ABC-001#12") == 12


@pytest.mark.parametrize("key", ["ABC-001", "", "ABC-001#", "ABC-001#x"])
def test_a_key_without_a_number_inside_has_none(key: str) -> None:
    assert nested_number(key) == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("abc-2 and ABC-002 are one key", ["ABC-002"]),
        ("XY-7, then ABC-1", ["XY-007", "ABC-001"]),
        ("a key of an unknown prefix: QQ-001", []),
        ("inside a word: MY-ABC-001, ABC-001x", []),
        ("ABC without a number", []),
    ],
)
def test_the_keys_that_a_text_names(text: str, expected: list[str]) -> None:
    assert numbered_keys_in(text, ["ABC", "XY"]) == expected


def test_a_text_names_no_key_when_there_are_no_prefixes() -> None:
    assert numbered_keys_in("ABC-001", []) == []
