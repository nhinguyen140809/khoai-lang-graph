"""Signing in by any sign-in method, and signing out."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.application.auth.sign_in_method import SignInMethod
    from khoailanggraph.modules.accounts.application.auth.user_sessions import (
        SessionClient,
        UserSessions,
    )
    from khoailanggraph.modules.accounts.domain.repositories import UserWriteRepository
    from khoailanggraph.shared.time.clock import Clock


class SignIn:
    """Opens a session for the user that a sign-in method identifies, and notes when they last
    signed in."""

    def __init__(self, users: UserWriteRepository, sessions: UserSessions, *, clock: Clock) -> None:
        self._users = users
        self._sessions = sessions
        self._clock = clock

    async def sign_in[Credentials](
        self,
        method: SignInMethod[Credentials],
        credentials: Credentials,
        client: SessionClient,
    ) -> str:
        """The raw token of a new session for the user of the credentials; `unauthenticated` when
        the method identifies no one, or a user whose account is disabled or deleted. The answer is
        the same in every case, so it never tells that an account exists."""
        user = await method.identify_user(credentials)
        if not user.may_sign_in():
            raise AppError(ErrorCode.UNAUTHENTICATED, messages.SIGN_IN_FAILED)
        user.record_sign_in(self._clock())
        await self._users.save(user)
        return await self._sessions.open_session(user.id, client)

    async def sign_out(self, token: str) -> None:
        """Close the session of a token; a token of no open session changes nothing."""
        await self._sessions.close_session(token)
