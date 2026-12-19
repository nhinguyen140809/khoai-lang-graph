"""How a value is written to a column that holds JSON."""

from __future__ import annotations

import json


def json_bytes(value: object) -> bytes:
    """The value as JSON text in UTF-8, with every character written as itself."""
    return json.dumps(value, ensure_ascii=False).encode("utf-8")
