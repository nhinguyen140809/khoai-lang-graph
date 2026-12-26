"""Changing the password of a signed-in user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.errors import field_invalid

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.accounts.application.user_sessions import UserSessions
    from khoailanggraph.modules.accounts.domain.password_rules import PasswordRules
    from khoailanggraph.modules.accounts.domain.password_verification import (
        PasswordHasher,
        PasswordVerifier,
    )
    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.clock import Clock


class PasswordChange:
    """Changes a password and signs the user out everywhere else."""

    def __init__(  # noqa: PLR0913 - one port for each thing that a change of password uses
        self,
        users: UserRepository,
        sessions: UserSessions,
        *,
        passwords: PasswordHasher,
        verifier: PasswordVerifier,
        rules: PasswordRules,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._passwords = passwords
        self._verifier = verifier
        self._rules = rules
        self._clock = clock

    async def change_password(
        self,
        user_id: UserId,
        current_session_id: UUID | None,
        current_password: str,
        new_password: str,
    ) -> None:
        """Change the password and revoke every other session of the user; the new password is
        long enough and differs from the current one."""
        user = await self._users.by_id(user_id)
        if user is None or not self._verifier.verify(user, current_password).matches:
            raise field_invalid(field="current_password", message=messages.PASSWORD_WRONG)
        too_short = self._rules.too_short_message(new_password)
        if too_short is not None:
            raise field_invalid(field="new_password", message=too_short)
        if new_password == current_password:
            raise field_invalid(field="new_password", message=messages.PASSWORD_UNCHANGED)
        user.change_password_hash(self._passwords.hash_password(new_password), self._clock())
        await self._users.save(user)
        await self._sessions.revoke_others(user.id, current_session_id)
