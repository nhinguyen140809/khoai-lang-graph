"""A limit on how often something may happen, counted by key.

The count is the generic cell rate algorithm, a form of the token bucket: a key may use its whole
limit at once, then gets one more request each time a part of the period has passed. Each key
needs one number, the time at which its bucket is full again, so a store changes it in one step
and several processes can share the store.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Protocol, override

if TYPE_CHECKING:
    from collections.abc import Callable

MICROSECOND = timedelta(microseconds=1)
MICROSECONDS_PER_SECOND = timedelta(seconds=1) // MICROSECOND
# How often a limiter asks its store to drop the keys that no longer count.
PURGE_INTERVAL = timedelta(minutes=1) // MICROSECOND


def epoch_microseconds() -> int:
    """The time of now. Whole numbers, so that a limit is exact."""
    return time.time_ns() // 1_000


@dataclass(frozen=True)
class RateLimit:
    """So many requests in a period."""

    requests: int
    period: timedelta

    def __post_init__(self) -> None:
        if self.requests < 1:
            msg = f"a rate limit lets at least one request through, not {self.requests}"
            raise ValueError(msg)

    @property
    def emission_interval(self) -> int:
        """The microseconds after which one more request is allowed."""
        return max(self.period // MICROSECOND // self.requests, 1)

    @property
    def burst_tolerance(self) -> int:
        """How far ahead of now, in microseconds, the arrival time of a key may be."""
        return self.emission_interval * (self.requests - 1)


class RateLimitStore(Protocol):
    """Keeps the theoretical arrival time of each key, in microseconds since the epoch."""

    async def take(self, key: str, limit: RateLimit, now: int) -> int | None:
        """Count one request and return None; over the limit, count nothing and return the
        arrival time of the key. The check and the change are one step."""

    async def purge(self, now: int) -> None:
        """Forget the keys whose arrival time has passed: they count as new."""


class MemoryRateLimitStore(RateLimitStore):
    """The times of one process, for the tasks of one event loop."""

    def __init__(self) -> None:
        self._arrivals: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._arrivals)

    @override
    async def take(self, key: str, limit: RateLimit, now: int) -> int | None:
        arrival = self._arrivals.get(key, now)
        if arrival > now + limit.burst_tolerance:
            return arrival
        self._arrivals[key] = max(arrival, now) + limit.emission_interval
        return None

    @override
    async def purge(self, now: int) -> None:
        self._arrivals = {key: at for key, at in self._arrivals.items() if at > now}


class RateLimiter:
    """Says whether a request of a key may pass now."""

    def __init__(
        self, store: RateLimitStore, clock: Callable[[], int] = epoch_microseconds
    ) -> None:
        self._store = store
        self._clock = clock
        self._next_purge = clock() + PURGE_INTERVAL

    async def retry_after(self, key: str, limit: RateLimit) -> int | None:
        """Count one request of the key; the whole seconds to wait when it is over the limit."""
        now = self._clock()
        if now >= self._next_purge:
            self._next_purge = now + PURGE_INTERVAL
            await self._store.purge(now)
        arrival = await self._store.take(key, limit, now)
        if arrival is None:
            return None
        wait = arrival - limit.burst_tolerance - now
        return max(math.ceil(wait / MICROSECONDS_PER_SECOND), 1)
