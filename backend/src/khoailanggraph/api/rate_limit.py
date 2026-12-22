"""The rate limit that the API counts before a route runs: all the requests of a user. A route
counts its own limits, such as the attempts to sign in (see `platform.http.rate_limit`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.api.errors import problem_response
from khoailanggraph.api.versions import API_ROOT
from khoailanggraph.features.me import UserRow
from khoailanggraph.platform.http.rate_limit import Counted, count, limits_of
from khoailanggraph.platform.http.request_state import user_of
from khoailanggraph.shared.types.errors import RateLimitedError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI, Request, Response


async def _count_request(request: Request) -> None:
    path = request.url.path
    if path.startswith(f"{API_ROOT}/") and (user := user_of(request, UserRow)) is not None:
        limit = limits_of(request).rate_limit_max_requests
        await count(request, Counted.REQUEST_OF_USER, str(user.id), limit)


def install(app: FastAPI) -> None:
    """Answer `429 rate_limited` to a user over the limit of all its requests."""

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            await _count_request(request)
        except RateLimitedError as error:
            return problem_response(error, request)
        return await call_next(request)

    app.middleware("http")(middleware)
