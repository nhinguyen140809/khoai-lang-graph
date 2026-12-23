"""A user of the app, and whether they may sign in."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID


class UserRole(StrEnum):
    """What an account may do."""

    USER = "user"
    ADMIN = "admin"


class UserStatus(StrEnum):
    """Whether an account may sign in."""

    ACTIVE = "active"
    DISABLED = "disabled"


@dataclass(slots=True, kw_only=True)
class User:
    """An account. The password is kept only as its hash; an account without one cannot sign in
    with a password."""

    id: UUID
    email: str
    password_hash: str | None
    display_name: str
    avatar_url: str | None
    role: UserRole
    status: UserStatus
    email_verified_at: datetime | None
    last_login_at: datetime | None
    monthly_budget_usd: float | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def is_deleted(self) -> bool:
        """Whether the user deleted the account."""
        return self.deleted_at is not None

    def may_sign_in(self) -> bool:
        """Whether the account is active and not deleted."""
        return not self.is_deleted() and self.status == UserStatus.ACTIVE


def normalized_email(email: str) -> str:
    """The form of an email address that the accounts are found by: two spellings that differ
    only in case are one address."""
    return email.lower()
