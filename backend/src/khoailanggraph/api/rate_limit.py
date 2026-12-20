"""The rate limits that hold for a request before its route runs: for an address that signs in, and
for all the requests of a user. The routes count the other limits themselves.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.api.errors import problem_response
from khoailanggraph.platform.http.rate_limits import Counted, count, limits_of
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI, Request, Response

API_PATH = "/api/v1/"
AUTH_PATHS = frozenset({f"{API_PATH}auth/login", f"{API_PATH}auth/register"})
UNKNOWN_ADDRESS = "unknown"


async def _count_request(request: Request) -> None:
    path = request.url.path
    user = getattr(request.state, "user", None)
    if request.method == "POST" and path in AUTH_PATHS:  # noqa: PLR2004 - older than the rule
        address = request.client.host if request.client else UNKNOWN_ADDRESS
        limit = limits_of(request).auth_attempts_per_minute
        await count(request, Counted.AUTH_OF_ADDRESS, address, limit)
    elif path.startswith(API_PATH) and user is not None:
        limit = limits_of(request).requests_per_minute
        await count(request, Counted.REQUEST_OF_USER, str(user.id), limit)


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
