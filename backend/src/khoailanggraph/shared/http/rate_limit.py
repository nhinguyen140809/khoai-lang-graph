"""The counting of the rate limits of the API: what is counted, for whom, and how many fit in a
minute. A count over its limit raises `RateLimitedError`, which the API responds to with 429."""

from __future__ import annotations

from enum import StrEnum
from hashlib import sha256
from typing import TYPE_CHECKING

from fastapi import Depends, Request

from khoailanggraph.shared.http.app_state import AppKey, platform_settings_of, state_of
from khoailanggraph.shared.http.guard_errors import raises
from khoailanggraph.shared.security.rate_limiter import MemoryRateLimitStore, RateLimit, RateLimiter
from khoailanggraph.shared.security.rate_limits import DatabaseRateLimitStore
from khoailanggraph.shared.settings import RateLimitStoreKind
from khoailanggraph.shared.types.errors import ErrorCode, RateLimitedError

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.shared.settings import RateLimitSettings


# The address of a request whose client is not known.
UNKNOWN_ADDRESS = "unknown"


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


# The limiter that every request of the process counts with.
RATE_LIMITER: AppKey[RateLimiter] = AppKey("rate_limiter")


def limits_of(request: Request) -> RateLimitSettings:
    """The rate limits of the app of the request."""
    return platform_settings_of(request.app).rate_limits


async def count(request: Request, counted: Counted, subject: str, max_requests: int) -> None:
    """Count one request of the subject; `RateLimitedError` when it is over its limit."""
    limiter = state_of(request.app, RATE_LIMITER)
    limit = RateLimit(max_requests, limits_of(request).rate_limit_period)
    wait = await limiter.retry_after(f"{counted}:{subject}", limit)
    if wait is not None:
        raise RateLimitedError(wait)


@raises(ErrorCode.RATE_LIMITED)
async def count_auth_attempt(request: Request) -> None:
    """Count one attempt to sign in or to register from the address of the request, whatever the
    account. A route that takes such attempts depends on it, so it counts even when the body is
    refused."""
    address = request.client.host if request.client else UNKNOWN_ADDRESS
    await count(
        request, Counted.AUTH_OF_ADDRESS, address, limits_of(request).rate_limit_max_auth_attempts
    )


# The mark of a route that takes attempts to sign in: `dependencies=[AuthAttempt]`.
AuthAttempt = Depends(count_auth_attempt)


async def count_login(request: Request, email: str) -> None:
    """Count one attempt to sign in to an account, whatever address it comes from and whether the
    account exists or not. The key is a hash: an email is personal and of any length."""
    account = sha256(email.lower().encode()).hexdigest()
    await count(
        request, Counted.LOGIN_OF_ACCOUNT, account, limits_of(request).rate_limit_max_login_attempts
    )


async def count_run_request(request: Request, user_id: object) -> None:
    """Count one request of a user that starts work of a model or lets it go on."""
    await count(
        request,
        Counted.RUN_REQUEST_OF_USER,
        str(user_id),
        limits_of(request).rate_limit_max_run_requests,
    )


async def count_request(request: Request, user_id: object) -> None:
    """Count one request of a user, whatever it asks for."""
    await count(
        request, Counted.REQUEST_OF_USER, str(user_id), limits_of(request).rate_limit_max_requests
    )
