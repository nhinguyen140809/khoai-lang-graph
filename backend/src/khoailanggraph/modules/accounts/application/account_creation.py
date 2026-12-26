"""Creating an account, whichever sign-in method it is made for."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain.user import User, UserRole, UserStatus
from khoailanggraph.modules.accounts.domain.user_settings import default_settings
from khoailanggraph.shared.types.aggregate_ids import UserId

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.domain.repositories import (
        UserSettingsWriteRepository,
        UserWriteRepository,
    )
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource


class AccountCreation:
    """Creates an active user with the default settings. A sign-in method checks what it needs
    first: registering with a password checks the email address and the password, and a method
    that trusts another identity provider links the identity it reads."""

    def __init__(
        self,
        users: UserWriteRepository,
        settings: UserSettingsWriteRepository,
        *,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._users = users
        self._settings = settings
        self._clock = clock
        self._new_id = new_id

    async def create_account(
        self, email: str, display_name: str, *, password_hash: str | None
    ) -> User:
        """Add the user and its default settings; `password_hash` is None for an account that
        signs in without a password."""
        now = self._clock()
        user = User(
            id=UserId(self._new_id()),
            email=email,
            password_hash=password_hash,
            display_name=display_name,
            avatar_url=None,
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
            email_verified_at=None,
            last_login_at=None,
            monthly_budget_usd=None,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self._users.add(user)
        await self._settings.add(default_settings(user.id, now))
        return user
