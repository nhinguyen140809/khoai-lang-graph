"""How a value of unknown type is narrowed to the type that a caller needs."""

from __future__ import annotations

from uuid import uuid4

from khoailanggraph.shared.narrowing import (
    list_or_empty,
    number_or_none,
    objects_in,
    stripped_text_or_empty,
    text_or_none,
    texts_in,
    uuid_or_none,
    whole_number_or_none,
)


def test_a_list_keeps_its_entries_and_anything_else_is_empty() -> None:
    assert list_or_empty([1, "a"]) == [1, "a"]
    assert list_or_empty({"a": 1}) == []
    assert list_or_empty(None) == []


def test_only_the_objects_of_a_list_are_kept() -> None:
    assert objects_in([{"key": "a"}, "b", 3]) == [{"key": "a"}]
    assert objects_in("not a list") == []


def test_every_entry_of_a_list_becomes_its_text() -> None:
    assert texts_in(["a", 2]) == ["a", "2"]
    assert texts_in(None) == []


def test_a_text_is_stripped_and_anything_else_is_empty() -> None:
    assert stripped_text_or_empty("  yes ") == "yes"
    assert stripped_text_or_empty(3) == ""


def test_none_stays_none_and_anything_else_becomes_its_text() -> None:
    assert text_or_none(None) is None
    assert text_or_none(7) == "7"


def test_a_whole_number_is_kept_but_not_a_boolean() -> None:
    assert whole_number_or_none(2) == 2
    flag: object = True
    assert whole_number_or_none(flag) is None
    assert whole_number_or_none("2") is None


def test_a_number_may_be_written_as_text() -> None:
    assert number_or_none("0.5") == 0.5
    assert number_or_none(2) == 2.0
    assert number_or_none("half") is None
    flag: object = False
    assert number_or_none(flag) is None


def test_a_text_that_is_no_uuid_gives_none() -> None:
    known = uuid4()
    assert uuid_or_none(str(known)) == known
    assert uuid_or_none("doc-1") is None
    assert uuid_or_none(None) is None
