"""The routes of the profile of the signed-in user."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    UserProfiles,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.profile.schemas import (
    ProfilePatch,
    ProfileResponse,
    profile_changes,
    profile_response,
)
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time

router = APIRouter(tags=["account"])


@router.get("/me")
async def me(user: CurrentUser, profiles: UserProfiles) -> ProfileResponse:
    """The signed-in user."""
    profile = await profiles.profile(user.id)
    return profile_response(profile)


@router.patch("/me")
async def patch_me(
    body: ProfilePatch, user: CurrentUser, profiles: UserProfiles
) -> ProfileResponse:
    """Change the display name and the avatar."""
    patched = await profiles.update_profile(user.id, profile_changes(body))
    return profile_response(patched)
