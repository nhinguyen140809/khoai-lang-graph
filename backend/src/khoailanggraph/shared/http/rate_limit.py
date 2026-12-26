"""The counting of the rate limits of the API: a request of a subject is counted under the prefix of
its limit, and the settings say how many fit in a period. A count over its limit raises
`RateLimitedError`, which the API responds to with 429. The modules name what they count; the limit
of all the requests of a user is here."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.http.state.app_state import AppKey, platform_settings_of, state_of
from khoailanggraph.shared.security.rate_limiter import MemoryRateLimitStore, RateLimit, RateLimiter
from khoailanggraph.shared.security.rate_limits import DatabaseRateLimitStore
from khoailanggraph.shared.settings import RateLimitStoreKind
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from fastapi import Request
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.shared.settings import RateLimitSettings


# The start of the keys of the limit of all the requests of a user.
REQUEST_OF_USER = "request-user"


def make_limiter(
    settings: RateLimitSettings, sessions: async_sessionmaker[AsyncSession]
) -> RateLimiter:
    """The limiter of a process, with the store that the settings name."""
    if settings.rate_limit_store is RateLimitStoreKind.DATABASE:
        return RateLimiter(DatabaseRateLimitStore(sessions))
    return RateLimiter(MemoryRateLimitStore())


# The limiter that every request of the process counts with.
RATE_LIMITER: AppKey[RateLimiter] = AppKey("rate_limiter")


def limits_of(request: Request) -> RateLimitSettings:
    """The rate limits of the app of the request."""
    return platform_settings_of(request.app).rate_limits


async def count(request: Request, key_prefix: str, subject: str, max_requests: int) -> None:
    """Count one request of the subject under the limit whose keys start with `key_prefix`;
    `RateLimitedError` when it is over its limit. Each limit has a prefix of its own."""
    limiter = state_of(request.app, RATE_LIMITER)
    limit = RateLimit(max_requests, limits_of(request).rate_limit_period)
    wait = await limiter.retry_after(f"{key_prefix}:{subject}", limit)
    if wait is not None:
        raise RateLimitedError(wait)


async def count_request(request: Request, user_id: object) -> None:
    """Count one request of a user, whatever it asks for."""
    await count(request, REQUEST_OF_USER, str(user_id), limits_of(request).rate_limit_max_requests)
