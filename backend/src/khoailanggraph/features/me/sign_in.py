"""Signing in with a password, and changing it, by the rules of the deployment."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.features.me import account, service
from khoailanggraph.features.me.messages import SIGN_IN_FAILED
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.me.account_schemas import PasswordBody
    from khoailanggraph.features.me.models import UserRow
    from khoailanggraph.settings import AuthSettings


class PasswordSignIn:
    """How long a session lasts and what a password must be come from the auth settings."""

    def __init__(self, session: AsyncSession, settings: AuthSettings) -> None:
        self._session = session
        self._settings = settings

    async def sign_in(self, email: str, password: str) -> str:
        """Open a session for the user of the credentials and return its raw token."""
        user = await service.authenticate(self._session, email, password)
        if user is None:
            raise AppError(ErrorCode.UNAUTHENTICATED, SIGN_IN_FAILED)
        lifetime = timedelta(days=self._settings.session_days)
        _row, token = await service.open_session(self._session, user, lifetime)
        return token

    async def change_password(
        self, user: UserRow, current_session_id: UUID | None, body: PasswordBody
    ) -> None:
        """Change the password and sign the user out of every other session."""
        await account.change_password(
            self._session, user, current_session_id, body, self._settings.min_password_length
        )
