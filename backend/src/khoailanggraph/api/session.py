"""The signed-in user of a request, found once from the session cookie before routing.

The rate limit counts requests per user, so the user is known before any route runs; the
routes that need one take `CurrentUser`, which refuses a request without a live session.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.me import SESSION_COOKIE, user_by_session_token
from khoailanggraph.platform.app_state import has_started, session_factory_of, settings_of
from khoailanggraph.platform.http.request_state import set_signed_in

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import Request, Response


async def session_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Keep the user of a live session cookie with the request, or no user."""
    set_signed_in(request, None)
    token = request.cookies.get(SESSION_COOKIE)
    settings = settings_of(request.app).auth
    if token is not None and has_started(request.app):
        async with session_factory_of(request.app)() as session:
            resolved = await user_by_session_token(
                session,
                token,
                touch_interval=settings.session_last_seen_interval,
            )
            if resolved is not None:
                user, live = resolved
                set_signed_in(request, user, live.id, live.user_id)
                await session.commit()
    return await call_next(request)
