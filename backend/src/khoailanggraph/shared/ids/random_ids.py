"""The ids of the app: their type, and the one source of new ones, as the clock is of the current
time. A test can replace how ids are made, and a change of the kind of id is made here once."""

from __future__ import annotations

from uuid import UUID, uuid4


def new_id() -> UUID:
    """Return a new random id."""
    return uuid4()


__all__ = ["UUID", "new_id"]
