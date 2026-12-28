"""How a value is written to a column that holds JSON, and read from it.

A read gives a new object each time, so changing it changes no row: the row changes when the result
of `json_bytes` is assigned to the column.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import JsonValue


def json_bytes(value: object) -> bytes:
    """The value as JSON text in UTF-8, with every character written as itself."""
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def json_bytes_with_text(value: object) -> bytes:
    """The value as JSON text in UTF-8, with every character written as itself; ids, times and
    other values that JSON cannot hold are written as their text."""
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")


def read_json(column: bytes | None) -> JsonValue:
    """The JSON value of a column, of any shape; None when the column holds nothing."""
    return _read(column)


def read_object(column: bytes | None) -> dict[str, JsonValue]:
    """The JSON object of a column; empty when the column holds nothing or something else."""
    value = _read(column)
    return value if isinstance(value, dict) else {}


def read_list(column: bytes | None) -> list[JsonValue]:
    """The JSON list of a column; empty when the column holds nothing or something else."""
    value = _read(column)
    return value if isinstance(value, list) else []


def read_objects(column: bytes | None) -> list[dict[str, JsonValue]]:
    """The JSON objects of a column that holds a list of them; an entry that is not an object is
    left out."""
    return [entry for entry in read_list(column) if isinstance(entry, dict)]


def _read(column: bytes | None) -> JsonValue:
    value: JsonValue = json.loads(column) if column else None
    return value
