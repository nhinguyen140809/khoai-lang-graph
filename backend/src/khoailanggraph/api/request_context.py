"""The id of each request, attached to every log line written while it is served."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.platform.ids import new_id

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import Request, Response

# The header that carries the id: read from the request when a proxy set it, always answered.
REQUEST_ID_HEADER = "X-Request-ID"
# An id sent by the client is kept only in this shape, so it cannot forge or split a log line.
_ACCEPTED_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


def request_id_of(request: Request) -> str | None:
    """The id given to the request by the middleware; None before it ran."""
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


async def request_context_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give the request an id, bind it to the log context while the request is served, and
    send it back in the response."""
    given = request.headers.get(REQUEST_ID_HEADER, "")
    request_id = given if _ACCEPTED_ID.fullmatch(given) else new_id().hex
    request.state.request_id = request_id
    with structlog.contextvars.bound_contextvars(request_id=request_id):
        response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request_id
    return response
