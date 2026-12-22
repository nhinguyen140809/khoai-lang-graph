"""The account routes: register, login, logout, me, and the settings (§5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from khoailanggraph.features.me import account, schemas, service
from khoailanggraph.features.me.current_user import SESSION_COOKIE, CurrentUser
from khoailanggraph.features.me.dependencies import (
    Cookie,  # noqa: TC001 - FastAPI reads the annotation at run time
    SignIn,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.platform.http import deps, rate_limit

router = APIRouter()


@router.post(
    "/auth/register",
    status_code=201,
    dependencies=[rate_limit.AuthAttempt],
)
async def register(
    body: schemas.RegisterBody,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> schemas.Me:
    """201 with the created user (register does not open a session)."""
    user = await service.register(db, body)
    return service.me_view(user)


@router.post("/auth/login", status_code=204, dependencies=[rate_limit.AuthAttempt])
async def login(
    request: Request,
    response: Response,
    body: schemas.LoginBody,
    sign_in: SignIn,
    cookie: Cookie,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> None:
    """204 with the session cookie; nothing else to read (§5)."""
    await rate_limit.count_login(request, body.email)
    cookie.set_on(response, await sign_in.sign_in(body.email, body.password))


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> None:
    """204: revoke the current session and drop the cookie."""
    cookie_token = request.cookies.get(SESSION_COOKIE, "")
    if cookie_token:
        await service.close_session(db, cookie_token)
    response.delete_cookie(key=SESSION_COOKIE, path="/")


@router.get("/me")
async def me(
    user: CurrentUser,
) -> schemas.Me:
    """The signed-in user."""
    return service.me_view(user)


@router.patch("/me")
async def patch_me(
    body: schemas.PatchMeBody,
    user: CurrentUser,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> schemas.Me:
    """Change the display name and the avatar."""
    patched = await service.patch_me(db, user, body)
    return service.me_view(patched)


@router.get("/me/settings")
async def get_settings(
    user: CurrentUser,
    db: deps.DbSession,
) -> schemas.UserSettings:
    """The settings; the theme follows the user across devices."""
    row = await service.load_settings(db, str(user.id))
    return service.settings_view(row)


@router.patch("/me/settings")
async def patch_settings(
    body: schemas.UserSettingsPatch,
    user: CurrentUser,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> schemas.UserSettings:
    """Change the settings that the body names; the others keep their values."""
    row = await account.update_settings(db, user, body)
    return service.settings_view(row)
