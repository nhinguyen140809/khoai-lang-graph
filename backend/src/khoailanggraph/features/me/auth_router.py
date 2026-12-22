"""The routes that open and close a session: register, login and logout. They are open to a visitor
without a session."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from khoailanggraph.features.me import schemas, service
from khoailanggraph.features.me.current_user import SESSION_COOKIE
from khoailanggraph.features.me.dependencies import (
    Cookie,  # noqa: TC001 - FastAPI reads the annotation at run time
    SignIn,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.platform.http import deps, rate_limit
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/register",
    status_code=201,
    dependencies=[rate_limit.AuthAttempt],
)
async def register(
    body: schemas.RegisterBody,
    db: deps.DbSession,
) -> schemas.Me:
    """201 with the created user (register does not open a session)."""
    user = await service.register(db, body)
    return service.me_view(user)


@router.post("/auth/login", status_code=204, dependencies=[rate_limit.AuthAttempt])
@raises(ErrorCode.UNAUTHENTICATED)
async def login(
    request: Request,
    response: Response,
    body: schemas.LoginBody,
    sign_in: SignIn,
    cookie: Cookie,
) -> None:
    """204 with the session cookie; nothing else to read."""
    await rate_limit.count_login(request, body.email)
    cookie.set_on(response, await sign_in.sign_in(body.email, body.password))


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: deps.DbSession,
) -> None:
    """204: revoke the current session and drop the cookie."""
    cookie_token = request.cookies.get(SESSION_COOKIE, "")
    if cookie_token:
        await service.close_session(db, cookie_token)
    response.delete_cookie(key=SESSION_COOKIE, path="/")
