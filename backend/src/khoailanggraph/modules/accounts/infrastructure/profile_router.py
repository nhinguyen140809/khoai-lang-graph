"""The routes of the profile of the signed-in user."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    UserProfiles,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.profile_schemas import (
    ProfilePatch,
    ProfileResponse,
    profile_response,
)
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time

router = APIRouter(tags=["account"])


@router.get("/me")
async def me(user: CurrentUser, profiles: UserProfiles) -> ProfileResponse:
    """The signed-in user."""
    return profile_response(await profiles.profile(user.id))


@router.patch("/me")
async def patch_me(
    body: ProfilePatch, user: CurrentUser, profiles: UserProfiles
) -> ProfileResponse:
    """Change the display name and the avatar."""
    patched = await profiles.update_profile(
        user.id, display_name=body.display_name, avatar_url=body.avatar_url
    )
    return profile_response(patched)
