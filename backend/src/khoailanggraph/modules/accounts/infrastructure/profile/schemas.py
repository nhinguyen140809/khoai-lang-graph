"""The request and response shapes of the profile of the signed-in user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.modules.accounts.application.profile import ProfileChanges, ProfileField
from khoailanggraph.modules.accounts.domain.user import UserRole, UserStatus
from khoailanggraph.shared.http.responses.field_names import given_fields
from khoailanggraph.shared.http.responses.serialization import IsoDatetime

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.domain.user import User


class ProfileResponse(BaseModel):
    """The account of the signed-in user."""

    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    display_name: str
    avatar_url: str | None
    role: UserRole
    status: UserStatus
    email_verified_at: IsoDatetime | None
    last_login_at: IsoDatetime | None
    monthly_budget_usd: float | None = Field(
        description="The budget of a month that the user set, in US dollars; null when none.",
        json_schema_extra={"deprecated": True},
    )
    created_at: IsoDatetime
    updated_at: IsoDatetime


class ProfilePatch(BaseModel):
    """The parts of the profile to change; a field left out keeps its value, and a null avatar
    removes the avatar."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    avatar_url: str | None = None


def profile_changes(patch: ProfilePatch) -> ProfileChanges:
    """The changes that a PATCH body names."""
    return ProfileChanges(
        given=given_fields(patch, ProfileField),
        display_name=patch.display_name,
        avatar_url=patch.avatar_url,
    )


def profile_response(user: User, monthly_budget_usd: float | None) -> ProfileResponse:
    """The profile of a user, with the budget of a month that they set."""
    return ProfileResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=user.role,
        status=user.status,
        email_verified_at=user.email_verified_at,
        last_login_at=user.last_login_at,
        monthly_budget_usd=monthly_budget_usd,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )
