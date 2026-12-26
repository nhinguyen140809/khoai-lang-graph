"""The one source of the current time, and of how long something took."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from khoailanggraph.shared.types.clock import MILLISECONDS_PER_SECOND


def utcnow() -> datetime:
    """Return the current time in UTC, time-zone aware."""
    return datetime.now(UTC)


def monotonic_now() -> float:
    """The time of a monotonic clock in seconds, to start a measure of how long something takes."""
    return time.monotonic()


def elapsed_ms(started: float) -> int:
    """The milliseconds since `started`, a time of `monotonic_now`."""
    return int((time.monotonic() - started) * MILLISECONDS_PER_SECOND)
