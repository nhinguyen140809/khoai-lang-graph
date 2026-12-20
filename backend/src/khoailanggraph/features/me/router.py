"""The account routes: register, login, logout, me, and the settings (§5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from khoailanggraph.features.me import account, schemas, service
from khoailanggraph.features.me.current_user import SESSION_COOKIE, CurrentUser
from khoailanggraph.features.me.messages import SIGN_IN_FAILED
from khoailanggraph.platform.http import deps, rate_limits
from khoailanggraph.shared.types.errors import AppError, ErrorCode

router = APIRouter()


def _set_session_cookie(response: Response, token: str, *, secure: bool) -> None:
    """The httpOnly session cookie (§3): the browser holds the raw token."""
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


@router.post("/auth/register", status_code=201)
async def register(
    body: schemas.RegisterBody,
    db: deps.DbSession,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> schemas.Me:
    """201 with the created user (register does not open a session)."""
    user = await service.register(db, body)
    return service.me_view(user)


@router.post("/auth/login", status_code=204)
async def login(
    request: Request,
    response: Response,
    body: schemas.LoginBody,
    db: deps.DbSession,
    settings: deps.CurrentSettings,
    _origin: Annotated[None, Depends(deps.check_origin)],
) -> None:
    """204 with the session cookie; nothing else to read (§5)."""
    await rate_limits.count_login(request, body.email)
    user = await service.authenticate(db, body.email, body.password)
    if user is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, SIGN_IN_FAILED)
    lifetime = settings.auth.session_lifetime
    _session_row, token = await service.open_session(db, user, lifetime)
    _set_session_cookie(response, token, secure=settings.auth.session_cookie_secure)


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
