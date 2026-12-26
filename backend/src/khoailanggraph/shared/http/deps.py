"""What a route takes from its request: the DB session, the settings and the origin check.

Every state-changing request passes the origin check: a POST/PATCH/PUT/DELETE with a foreign
`Origin` is rejected with 403, the browser being the only client and the same origin deployed. A
request that carries no `Origin` at all is refused too, so a script or a tool must send one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from khoailanggraph.shared.http.responses import messages
from khoailanggraph.shared.http.responses.guard_errors import SAFE_METHODS, UNSAFE_METHODS, raises
from khoailanggraph.shared.http.state.app_state import platform_settings_of, session_factory_of
from khoailanggraph.shared.settings import AppEnv
from khoailanggraph.shared.types.errors import ErrorCode, forbidden

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from khoailanggraph.shared.settings import PlatformSettings

# How long a client keeps an answer: without end, or not without asking the server again.
KEPT_FOREVER = "public, max-age=31536000, immutable"
ASKED_AGAIN = "no-cache"


def session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """What opens a session for work that outlives the session of the request."""
    return session_factory_of(request.app)


async def db_session(request: Request) -> AsyncGenerator[AsyncSession]:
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


# `function`: the commit ends before the response is sent, so the client finds what it was told was
# written, and a commit that fails is an error of the request.
DbSession = Annotated[AsyncSession, Depends(db_session, scope="function")]


@raises(ErrorCode.FORBIDDEN, methods=UNSAFE_METHODS)
def check_origin(
    request: Request,
    origin: Annotated[str | None, Header()] = None,
) -> None:
    """Reject a state change from another origin (CSRF).

    The `Origin` must equal the origin of the application: the host of the request itself, or one
    of the configured `csrf_allowed_origins`, for a proxy that serves the API under its own origin.
    A request with a method other than GET or HEAD must carry the header: a missing `Origin` is a
    403, not a pass.
    """
    if request.method in SAFE_METHODS:
        return
    if origin is None:
        raise forbidden(messages.ORIGIN_CHECK_FAILED)
    http = platform_settings_of(request.app).http
    request_host = request.url.netloc
    origin_host = origin.removeprefix("https://").removeprefix("http://")
    allowed_hosts = {request_host} | {
        allowed.removeprefix("https://").removeprefix("http://")
        for allowed in http.csrf_allowed_origins
    }
    if origin_host not in allowed_hosts:
        raise forbidden(messages.ORIGIN_CHECK_FAILED)


# The mark of a router whose state-changing routes check the origin: `dependencies=[OriginCheck]`.
OriginCheck = Depends(check_origin)


def platform_settings(request: Request) -> PlatformSettings:
    """The settings of the platform that the app was created with."""
    return platform_settings_of(request.app)


CurrentPlatformSettings = Annotated["PlatformSettings", Depends(platform_settings)]


def published_file_cache(settings: CurrentPlatformSettings) -> str:
    """How long a client keeps one version of a published file: in the local environment the file
    is still edited in place, so the client asks for it each time."""
    is_local = settings.app.app_env == AppEnv.LOCAL
    return ASKED_AGAIN if is_local else KEPT_FOREVER


PublishedFileCache = Annotated[str, Depends(published_file_cache)]
