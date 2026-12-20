"""Shared request dependencies: the session, the DB session and CSRF.

Every protected endpoint depends on `current_user` (session cookie). Every
state-changing request passes the origin check: a POST/PATCH/PUT/DELETE with
a foreign `Origin` is rejected with 403, the browser being the only client
and the same origin deployed (docs/API.md §3). A request that carries no
`Origin` at all is refused too, so a script or a tool must send one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from khoailanggraph.api.messages import ORIGIN_CHECK_FAILED
from khoailanggraph.platform.app_state import session_factory_of, settings_of
from khoailanggraph.settings import AppEnv
from khoailanggraph.shared.types.errors import forbidden, unauthenticated

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from khoailanggraph.features.me.models import UserRow
    from khoailanggraph.settings import Settings

SESSION_COOKIE = "khoailanggraph_session"

# How long a client keeps an answer: without end, or not without asking the server again.
KEPT_FOREVER = "public, max-age=31536000, immutable"
ASKED_AGAIN = "no-cache"


def session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """What opens a session for work that outlives the session of the request."""
    return session_factory_of(request.app)


async def db_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """The request's DB session, committed-or-rolled-back on handler exit."""
    session = session_factory_of(request.app)()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


DbSession = Annotated[AsyncSession, Depends(db_session)]


def check_origin(
    request: Request,
    origin: Annotated[str | None, Header()] = None,
) -> None:
    """Reject cross-origin state changes (the CSRF rule of docs/API.md).

    The `Origin` must equal the application origin: the backend's own request
    host, or one of the configured `csrf_allowed_origins` (dev proxies /api
    from the Next.js server, so the application origin is the frontend's).
    §3: every request with a method other than GET or HEAD must carry the
    header — a missing Origin is a 403, not a pass.
    """
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if origin is None:
        raise forbidden(ORIGIN_CHECK_FAILED)
    http = settings_of(request.app).http
    request_host = request.url.netloc
    origin_host = origin.removeprefix("https://").removeprefix("http://")
    allowed_hosts = {request_host} | {
        allowed.removeprefix("https://").removeprefix("http://")
        for allowed in http.csrf_allowed_origins
    }
    if origin_host not in allowed_hosts:
        raise forbidden(ORIGIN_CHECK_FAILED)


def app_settings(request: Request) -> Settings:
    """The settings the app was created with."""
    return settings_of(request.app)


CurrentSettings = Annotated["Settings", Depends(app_settings)]


def published_file_cache(settings: CurrentSettings) -> str:
    """How long a client keeps one version of a published file: in the local environment the file
    is still edited in place, so the client asks for it each time."""
    is_local = settings.app.app_env == AppEnv.LOCAL
    return ASKED_AGAIN if is_local else KEPT_FOREVER


PublishedFileCache = Annotated[str, Depends(published_file_cache)]


async def require_user(request: Request) -> UserRow:
    """The signed-in user that the session middleware found; 401 without one."""
    user: UserRow | None = getattr(request.state, "user", None)
    if user is None:
        raise unauthenticated()
    return user


CurrentUser = Annotated["UserRow", Depends(require_user)]
