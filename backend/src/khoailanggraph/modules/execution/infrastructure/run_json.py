"""How a walk of a run writes the values it stores to columns that hold JSON."""

from __future__ import annotations

import json


def run_json_bytes(value: object) -> bytes:
    """The value as JSON text in UTF-8; ids, times and other values that JSON cannot hold are
    written as their text."""
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
