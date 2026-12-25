"""The one source of the current time."""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Return the current time in UTC, time-zone aware."""
    return datetime.now(UTC)
