"""The page of a list as a request asks for it and as a response carries it."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Annotated, TypeVar

from fastapi import Query
from pydantic import BaseModel, BeforeValidator

from khoailanggraph.shared.http.responses import messages

ItemT = TypeVar("ItemT")

MAX_LIMIT = 200
DEFAULT_LIMIT = 50


def encode_cursor(offset: int) -> str:
    """The opaque cursor that stands for the position `offset` in a list."""
    raw = json.dumps({"s": offset}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(value: object) -> int:
    """The position a cursor of `encode_cursor` stands for; a value that is no such cursor is an
    error of the request."""
    if isinstance(value, int):
        return value
    try:
        decoded = json.loads(base64.urlsafe_b64decode(f"{value}==="))
        offset = decoded["s"]
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        msg = messages.CURSOR_INVALID
        raise ValueError(msg) from exc
    if not isinstance(offset, int) or offset < 0:
        msg = messages.CURSOR_INVALID
        raise ValueError(msg)
    return offset


# The `?cursor=` of a list: the opaque string of the page before, read as a position.
Cursor = Annotated[
    int,
    BeforeValidator(decode_cursor),
    Query(ge=0, json_schema_extra={"type": "string"}),
]

# The `?limit=` of a list: how many items a page holds at most. A route gives it a default,
# `DEFAULT_LIMIT` unless the list is read whole, as an outline is.
PageLimit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]


class Page[ItemT](BaseModel):
    """Every list endpoint answers `{ items, next_cursor }`; the cursor is opaque, and a list that
    pages by position gives that position as a number."""

    items: list[ItemT]
    next_cursor: str | None

    @classmethod
    def by_position(cls, *, items: list[ItemT], next_position: int | None) -> Page[ItemT]:
        """A page of a list that pages by position, whose next page starts at `next_position`; the
        last page has none."""
        return cls(
            items=items,
            next_cursor=None if next_position is None else encode_cursor(next_position),
        )
