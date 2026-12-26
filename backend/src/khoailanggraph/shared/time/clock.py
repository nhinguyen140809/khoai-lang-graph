"""The clock that the application layer of a module reads the time from, so a test can set it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

# The current time, time-zone aware.
type Clock = Callable[[], datetime]
# The seconds of a monotonic clock, to measure how long something takes.
type MonotonicClock = Callable[[], float]

MILLISECONDS_PER_SECOND = 1000
