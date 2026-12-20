"""The rate limits that the API counts before a route runs: the attempts to sign in or to register
from an address, and all the requests of a user. A route counts its own limits (see
`platform.http.rate_limit`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.api.errors import problem_response
from khoailanggraph.features.me import UserRow
from khoailanggraph.platform.http.rate_limit import Counted, count, limits_of
from khoailanggraph.platform.http.request_state import user_of
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI, Request, Response

API_PATH = "/api/v1/"
AUTH_PATHS = frozenset({f"{API_PATH}auth/login", f"{API_PATH}auth/register"})
UNKNOWN_ADDRESS = "unknown"


async def _count_request(request: Request) -> None:
    path = request.url.path
    if request.method == "POST" and path in AUTH_PATHS:  # noqa: PLR2004 - older than the rule
        address = request.client.host if request.client else UNKNOWN_ADDRESS
        limit = limits_of(request).rate_limit_max_auth_attempts
        await count(request, Counted.AUTH_OF_ADDRESS, address, limit)
    elif path.startswith(API_PATH) and (user := user_of(request, UserRow)) is not None:
        limit = limits_of(request).rate_limit_max_requests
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
