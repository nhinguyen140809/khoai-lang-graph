"""A key gets its limit at once and then one request per part of the period, in each store."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import func, select

from khoailanggraph.composition.container import container_of
from khoailanggraph.shared.database.db import make_async_engine, make_session_factory
from khoailanggraph.shared.security.rate_limiter import MemoryRateLimitStore, RateLimit, RateLimiter
from khoailanggraph.shared.security.rate_limits import DatabaseRateLimitStore, RateLimitRow
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.shared.security.rate_limiter import RateLimitStore

SECOND = 1_000_000
# One more request each 20 seconds.
THREE_A_MINUTE = RateLimit(3, timedelta(minutes=1))


class Clock:
    """A time that a test moves."""

    def __init__(self) -> None:
        self.now = 1_800_000_000 * SECOND

    def __call__(self) -> int:
        return self.now

    def pass_seconds(self, seconds: int) -> None:
        self.now += seconds * SECOND


@pytest.fixture
async def sessions(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    settings = make_settings(database_url=f"sqlite:///{tmp_path / 'limits.db'}")
    async with open_app(settings) as app:
        yield container_of(app).session_factory()


@pytest.fixture(params=["memory", "database"])
def store(
    request: pytest.FixtureRequest, sessions: async_sessionmaker[AsyncSession]
) -> RateLimitStore:
    return MemoryRateLimitStore() if request.param == "memory" else DatabaseRateLimitStore(sessions)


async def test_a_key_over_its_limit_waits_for_the_next_part_of_the_period(
    store: RateLimitStore,
) -> None:
    clock = Clock()
    limiter = RateLimiter(store, clock)

    answers = [await limiter.retry_after("a", THREE_A_MINUTE) for _ in range(5)]
    assert answers == [None, None, None, 20, 20]

    clock.pass_seconds(19)
    assert await limiter.retry_after("a", THREE_A_MINUTE) == 1
    clock.pass_seconds(1)
    assert await limiter.retry_after("a", THREE_A_MINUTE) is None
    assert await limiter.retry_after("a", THREE_A_MINUTE) == 20


async def test_a_key_that_rested_has_its_whole_limit_and_no_more(store: RateLimitStore) -> None:
    clock = Clock()
    limiter = RateLimiter(store, clock)
    for _ in range(3):
        await limiter.retry_after("a", THREE_A_MINUTE)

    clock.pass_seconds(3600)

    answers = [await limiter.retry_after("a", THREE_A_MINUTE) for _ in range(4)]
    assert answers == [None, None, None, 20]


async def test_keys_are_counted_apart(store: RateLimitStore) -> None:
    limiter = RateLimiter(store, Clock())
    one = RateLimit(1, timedelta(minutes=1))

    assert await limiter.retry_after("a", one) is None
    assert await limiter.retry_after("b", one) is None
    assert await limiter.retry_after("a", one) == 60


async def test_the_keys_that_no_longer_count_are_dropped_from_memory() -> None:
    clock, store = Clock(), MemoryRateLimitStore()
    limiter = RateLimiter(store, clock)
    for number in range(50):
        await limiter.retry_after(f"old-{number}", THREE_A_MINUTE)

    clock.pass_seconds(61)
    await limiter.retry_after("new", THREE_A_MINUTE)

    assert len(store) == 1


async def test_the_keys_that_no_longer_count_are_dropped_from_the_database(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    clock = Clock()
    limiter = RateLimiter(DatabaseRateLimitStore(sessions), clock)
    await limiter.retry_after("old", THREE_A_MINUTE)

    clock.pass_seconds(61)
    await limiter.retry_after("new", THREE_A_MINUTE)

    async with sessions() as session:
        assert (await session.scalars(select(RateLimitRow.key))).all() == ["new"]


async def test_processes_that_share_the_database_share_the_limit(tmp_path: Path) -> None:
    settings = make_settings(database_url=f"sqlite:///{tmp_path / 'shared.db'}")
    async with open_app(settings):  # makes the tables
        engines = [make_async_engine(settings.database) for _ in range(2)]
        clock = Clock()
        limiters = [
            RateLimiter(DatabaseRateLimitStore(make_session_factory(engine)), clock)
            for engine in engines
        ]
        five = RateLimit(5, timedelta(minutes=1))
        try:
            answers = await asyncio.gather(
                *(limiter.retry_after("a", five) for limiter in limiters for _ in range(6))
            )
            async with make_session_factory(engines[0])() as session:
                rows = await session.scalar(select(func.count()).select_from(RateLimitRow))
        finally:
            for engine in engines:
                await engine.dispose()

    assert answers.count(None) == 5
    assert rows == 1


def test_a_limit_lets_at_least_one_request_through() -> None:
    with pytest.raises(ValueError, match="at least one"):
        RateLimit(0, timedelta(minutes=1))
