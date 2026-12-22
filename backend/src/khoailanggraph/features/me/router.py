"""The routes of the signed-in user: the profile and the settings."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.features.me import account, schemas, service
from khoailanggraph.features.me.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time

router = APIRouter(tags=["account"])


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
) -> schemas.UserSettings:
    """Change the settings that the body names; the others keep their values."""
    row = await account.update_settings(db, user, body)
    return service.settings_view(row)
