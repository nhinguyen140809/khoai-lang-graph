"""What the rate limits count, for whom, and how many requests fit in a minute."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from hashlib import sha256
from typing import TYPE_CHECKING

from khoailanggraph.platform.rate_limits import DatabaseRateLimitStore
from khoailanggraph.settings import RateLimitStoreKind
from khoailanggraph.shared.rate_limit import MemoryRateLimitStore, RateLimit, RateLimiter
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from fastapi import Request
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.settings import RateLimitSettings

PERIOD = timedelta(minutes=1)


class Counted(StrEnum):
    """What a limit counts; the start of its keys."""

    AUTH_OF_ADDRESS = "auth-address"
    LOGIN_OF_ACCOUNT = "login-account"
    REQUEST_OF_USER = "request-user"
    RUN_REQUEST_OF_USER = "run-request-user"


def make_limiter(
    settings: RateLimitSettings, sessions: async_sessionmaker[AsyncSession]
) -> RateLimiter:
    """The limiter of a process, with the store that the settings name."""
    if settings.rate_limit_store is RateLimitStoreKind.DATABASE:
        return RateLimiter(DatabaseRateLimitStore(sessions))
    return RateLimiter(MemoryRateLimitStore())


async def count(request: Request, counted: Counted, subject: str, per_minute: int) -> None:
    """Count one request of a subject, and refuse it when it is over the limit of the minute."""
    limiter: RateLimiter = request.app.state.rate_limiter
    wait = await limiter.retry_after(f"{counted}:{subject}", RateLimit(per_minute, PERIOD))
    if wait is not None:
        raise RateLimitedError(wait)


def limits_of(request: Request) -> RateLimitSettings:
    """The limits that the app was created with."""
    limits: RateLimitSettings = request.app.state.settings.rate_limits
    return limits


async def count_login(request: Request, email: str) -> None:
    """Count one attempt to sign in to an account, whatever address it comes from and whether the
    account exists or not. The key is a hash: an email is personal and of any length."""
    account = sha256(email.lower().encode()).hexdigest()
    await count(
        request,
        Counted.LOGIN_OF_ACCOUNT,
        account,
        limits_of(request).login_attempts_per_minute,
    )


async def count_run_request(request: Request, user_id: object) -> None:
    """Count one request of a user that starts work of a model or lets it go on."""
    await count(
        request,
        Counted.RUN_REQUEST_OF_USER,
        str(user_id),
        limits_of(request).run_requests_per_minute,
    )
