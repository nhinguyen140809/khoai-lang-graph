"""A user of the app, and whether they may sign in."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.soft_deletion import SoftDeletable

if TYPE_CHECKING:
    from datetime import datetime

    from khoailanggraph.shared.types.aggregate_ids import UserId


class UserRole(StrEnum):
    """What an account may do."""

    USER = "user"
    ADMIN = "admin"


class UserStatus(StrEnum):
    """Whether an account may sign in."""

    ACTIVE = "active"
    DISABLED = "disabled"


@dataclass(slots=True, kw_only=True)
class User(SoftDeletable):
    """An account. The password is kept only as its hash; an account without one cannot sign in
    with a password."""

    id: UserId
    email: str
    password_hash: str | None
    display_name: str
    avatar_url: str | None
    role: UserRole
    status: UserStatus
    email_verified_at: datetime | None
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def may_sign_in(self) -> bool:
        """Whether the account is active and not deleted."""
        return not self.is_deleted() and self.status == UserStatus.ACTIVE

    def change_display_name(self, display_name: str, now: datetime) -> bool:
        """Show the user under the name, the text without the whitespace around it; True when it
        differs from the name they had, and only then the time of the last change moves."""
        self.check_not_deleted(messages.USER_NOT_FOUND)
        trimmed = display_name.strip()
        if trimmed == self.display_name:
            return False
        self.display_name = trimmed
        self.updated_at = now
        return True

    def change_avatar(self, avatar_url: str | None, now: datetime) -> bool:
        """Show the picture at the address, or none when it is None; True when it differs from
        the avatar they had, and only then the time of the last change moves."""
        self.check_not_deleted(messages.USER_NOT_FOUND)
        if avatar_url == self.avatar_url:
            return False
        self.avatar_url = avatar_url
        self.updated_at = now
        return True

    def change_password_hash(self, password_hash: str, now: datetime) -> None:
        """Keep the hash of a new password in place of the one they had."""
        self.check_not_deleted(messages.USER_NOT_FOUND)
        self.password_hash = password_hash
        self.updated_at = now

    def renew_password_hash(self, password_hash: str) -> None:
        """Keep a hash of the same password made in a newer way; the password does not change, so
        the time of the last change stays."""
        self.check_not_deleted(messages.USER_NOT_FOUND)
        self.password_hash = password_hash

    def record_sign_in(self, now: datetime) -> None:
        """Keep the time of the last sign-in; the account itself does not change."""
        self.check_not_deleted(messages.USER_NOT_FOUND)
        self.last_login_at = now


def normalized_email(email: str) -> str:
    """The form of an email address that the accounts are found by: two spellings that differ
    only in case are one address."""
    return email.lower()
