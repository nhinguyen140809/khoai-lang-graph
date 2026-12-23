"""Changing the password of a signed-in user."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.errors import field_invalid

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.accounts.application.ports import PasswordHasher
    from khoailanggraph.modules.accounts.application.user_sessions import UserSessions
    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.shared.types.clock import Clock


@dataclass(frozen=True, slots=True)
class PasswordRules:
    """What a new password must be, set by the deployment."""

    min_length: int

    def too_short_message(self, password: str) -> str | None:
        """Why the password is too short; None when it is long enough."""
        if len(password) >= self.min_length:
            return None
        return messages.PASSWORD_TOO_SHORT.format(length=self.min_length)


class PasswordChange:
    """Changes a password and signs the user out everywhere else."""

    def __init__(
        self,
        users: UserRepository,
        sessions: UserSessions,
        *,
        passwords: PasswordHasher,
        rules: PasswordRules,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._passwords = passwords
        self._rules = rules
        self._clock = clock

    async def change_password(
        self,
        user_id: UUID,
        current_session_id: UUID | None,
        current_password: str,
        new_password: str,
    ) -> None:
        """Change the password and revoke every other session of the user; the new password is
        long enough and differs from the current one."""
        user = await self._users.by_id(user_id)
        stored = user.password_hash if user is not None and user.password_hash else ""
        if user is None or not stored:
            raise field_invalid(field="current_password", message=messages.PASSWORD_WRONG)
        if not self._passwords.verify_and_renew(current_password, stored).matches:
            raise field_invalid(field="current_password", message=messages.PASSWORD_WRONG)
        too_short = self._rules.too_short_message(new_password)
        if too_short is not None:
            raise field_invalid(field="new_password", message=too_short)
        if new_password == current_password:
            raise field_invalid(field="new_password", message=messages.PASSWORD_UNCHANGED)
        now = self._clock()
        user.password_hash = self._passwords.hash_password(new_password)
        user.updated_at = now
        await self._users.save(user)
        await self._sessions.revoke_others(user.id, current_session_id)
