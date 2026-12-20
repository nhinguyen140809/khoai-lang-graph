"""The rate limits of the API: what is counted, for whom, and how many fit in a minute.

Three limits are for a route and are counted by it (see `deps`) or by its path; the limit on all
the requests of a user is counted here, before the route runs.
"""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from hashlib import sha256
from typing import TYPE_CHECKING

from khoailanggraph.api.errors import problem_response
from khoailanggraph.platform.rate_limits import DatabaseRateLimitStore
from khoailanggraph.settings import RateLimitStoreKind
from khoailanggraph.shared.rate_limit import MemoryRateLimitStore, RateLimit, RateLimiter
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI, Request, Response
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.settings import RateLimitSettings

PERIOD = timedelta(minutes=1)
API_PATH = "/api/v1/"
AUTH_PATHS = frozenset({f"{API_PATH}auth/login", f"{API_PATH}auth/register"})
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


async def _count(request: Request, counted: Counted, subject: str, per_minute: int) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    wait = await limiter.retry_after(f"{counted}:{subject}", RateLimit(per_minute, PERIOD))
    if wait is not None:
        raise RateLimitedError(wait)


def _limits(request: Request) -> RateLimitSettings:
    limits: RateLimitSettings = request.app.state.settings.rate_limits
    return limits


async def count_login(request: Request, email: str) -> None:
    """Count one attempt to sign in to an account, whatever address it comes from and whether the
    account exists or not. The key is a hash: an email is personal and of any length."""
    account = sha256(email.lower().encode()).hexdigest()
    await _count(
        request,
        Counted.LOGIN_OF_ACCOUNT,
        account,
        _limits(request).login_attempts_per_minute,
    )


async def count_run_request(request: Request, user_id: object) -> None:
    """Count one request of a user that starts work of a model or lets it go on."""
    await _count(
        request,
        Counted.RUN_REQUEST_OF_USER,
        str(user_id),
        _limits(request).run_requests_per_minute,
    )


async def _count_request(request: Request) -> None:
    path = request.url.path
    user = getattr(request.state, "user", None)
    if request.method == "POST" and path in AUTH_PATHS:  # noqa: PLR2004 - older than the rule
        address = request.client.host if request.client else UNKNOWN_ADDRESS
        limit = _limits(request).auth_attempts_per_minute
        await _count(request, Counted.AUTH_OF_ADDRESS, address, limit)
    elif path.startswith(API_PATH) and user is not None:
        limit = _limits(request).requests_per_minute
        await _count(request, Counted.REQUEST_OF_USER, str(user.id), limit)


def install(app: FastAPI) -> None:
    """Answer `429 rate_limited` to a user or an address over its limit."""

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            await _count_request(request)
        except RateLimitedError as error:
            return problem_response(error, request)
        return await call_next(request)

    app.middleware("http")(middleware)
