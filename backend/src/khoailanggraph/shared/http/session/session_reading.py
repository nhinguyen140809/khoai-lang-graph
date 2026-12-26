"""The signed-in user of a request, found once from the session cookie before routing.

The rate limit counts requests per user, so the user is known before any route runs; the
routes that need one take `CurrentUser`, which refuses a request without a live session. The
module that keeps the sessions reads them through `SessionReader`, which the composition root
provides under `SESSION_READER`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.http.session.session_cookie import SessionTokenCookie
from khoailanggraph.shared.http.state.app_state import AppKey, has_started, state_of
from khoailanggraph.shared.http.state.request_state import set_signed_in

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import Request, Response

    from khoailanggraph.shared.http.state.request_state import SignedInUser


class SessionReader(Protocol):
    """Finds the signed-in user of a session token."""

    async def signed_in_user(self, token: str) -> SignedInUser | None:
        """The user and the session of a token; None without a live session."""
        ...


SESSION_READER: AppKey[SessionReader] = AppKey("session_reader")


async def session_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Keep the user of a live session cookie with the request, or no user."""
    set_signed_in(request, None)
    token = SessionTokenCookie.token_of(request)
    if token is not None and has_started(request.app):
        reader = state_of(request.app, SESSION_READER)
        set_signed_in(request, await reader.signed_in_user(token))
    return await call_next(request)
