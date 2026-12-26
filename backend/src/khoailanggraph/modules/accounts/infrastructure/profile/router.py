"""The routes of the profile of the signed-in user."""

from __future__ import annotations

from typing import TYPE_CHECKING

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
from khoailanggraph.modules.usage import BudgetPeriod
from khoailanggraph.modules.usage.adapters import budget_repository
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.user_id import UserId

router = APIRouter(tags=["account"])


async def _monthly_budget_usd(db: AsyncSession, user_id: UserId) -> float | None:
    return await budget_repository(db).limit_usd_of(user_id, BudgetPeriod.MONTH)


@router.get("/me")
async def me(user: CurrentUser, profiles: UserProfiles, db: deps.DbSession) -> ProfileResponse:
    """The signed-in user."""
    profile = await profiles.profile(user.id)
    return profile_response(profile, await _monthly_budget_usd(db, user.id))


@router.patch("/me")
async def patch_me(
    body: ProfilePatch, user: CurrentUser, profiles: UserProfiles, db: deps.DbSession
) -> ProfileResponse:
    """Change the display name and the avatar."""
    patched = await profiles.update_profile(user.id, profile_changes(body))
    return profile_response(patched, await _monthly_budget_usd(db, user.id))
