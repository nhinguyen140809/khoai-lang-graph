"""The rate limits that several processes share, in the database."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import BigInteger, String, case, delete, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import SQLITE, Base
from khoailanggraph.shared.security.rate_limiter import RateLimit, RateLimitStore

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class RateLimitRow(Base):
    """One key that was counted lately. The time has no index: the table stays small, and
    PostgreSQL updates a row in place only when no index holds the changed column."""

    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    # Microseconds since the epoch.
    theoretical_arrival_time: Mapped[int] = mapped_column(BigInteger, nullable=False)


class DatabaseRateLimitStore(RateLimitStore):
    """Counts each request in a transaction of its own, so a request that fails still counts."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    @override
    async def take(self, key: str, limit: RateLimit, now: int) -> int | None:
        arrival = RateLimitRow.theoretical_arrival_time
        async with self._sessions.begin() as session:
            insert = (
                sqlite.insert if session.get_bind().dialect.name == SQLITE else postgresql.insert
            )
            counted = await session.scalar(
                insert(RateLimitRow)
                .values(key=key, theoretical_arrival_time=now + limit.emission_interval)
                .on_conflict_do_update(
                    index_elements=[RateLimitRow.key],
                    set_={
                        arrival.key: case((arrival > now, arrival), else_=now)
                        + limit.emission_interval
                    },
                    where=arrival <= now + limit.burst_tolerance,
                )
                .returning(RateLimitRow.key)
            )
            if counted is not None:
                return None
            refused = await session.scalar(select(arrival).where(RateLimitRow.key == key))
            return now if refused is None else refused

    @override
    async def purge(self, now: int) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(RateLimitRow).where(RateLimitRow.theoretical_arrival_time <= now)
            )
