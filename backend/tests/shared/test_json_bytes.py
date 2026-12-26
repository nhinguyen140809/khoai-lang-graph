"""How a JSON column is written and read."""

from __future__ import annotations

import pytest

from khoailanggraph.shared.database.json_bytes import json_bytes, read_list, read_object


def test_a_value_is_read_back_as_it_was_written() -> None:
    assert read_object(json_bytes({"title": "Đặt phòng"})) == {"title": "Đặt phòng"}
    assert read_list(json_bytes([1, {"a": None}])) == [1, {"a": None}]


def test_every_character_is_stored_as_itself() -> None:
    assert json_bytes("phòng") == '"phòng"'.encode()


@pytest.mark.parametrize("column", [None, b"", b"null", b"3"])
def test_a_column_without_the_expected_json_reads_as_empty(column: bytes | None) -> None:
    assert read_object(column) == {}
    assert read_list(column) == []


def test_a_list_is_not_an_object() -> None:
    assert read_object(b"[1]") == {}
    assert read_list(b'{"a": 1}') == []


def test_each_read_gives_a_new_value() -> None:
    column = json_bytes(["a"])

    read_list(column).append("b")

    assert read_list(column) == ["a"]
