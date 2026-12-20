"""The signed-in user of a request, found once from the session cookie before routing.

The rate limit counts requests per user, so the user is known before any route runs; the
routes that need one take `CurrentUser`, which refuses a request without a live session.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.api.deps import SESSION_COOKIE
from khoailanggraph.features.me import user_by_session_token
from khoailanggraph.platform.app_state import has_started, session_factory_of, settings_of

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import Request, Response


async def session_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Put the user of a live session cookie on `request.state`, or None."""
    request.state.user = None
    token = request.cookies.get(SESSION_COOKIE)
    settings = settings_of(request.app).auth
    if token is not None and has_started(request.app):
        async with session_factory_of(request.app)() as session:
            resolved = await user_by_session_token(
                session, token, touch_interval=timedelta(seconds=settings.session_touch_seconds)
            )
            if resolved is not None:
                request.state.user, live = resolved
                request.state.session_id = live.id
                await session.commit()
    return await call_next(request)
