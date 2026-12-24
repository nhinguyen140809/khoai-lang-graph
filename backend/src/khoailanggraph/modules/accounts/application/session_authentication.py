"""Session authentication: the user behind the token of a session, when the session is live."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from datetime import timedelta

    from khoailanggraph.modules.accounts.application.ports import SessionTokens
    from khoailanggraph.modules.accounts.domain.repositories import (
        UserReadRepository,
        UserSessionRepository,
    )
    from khoailanggraph.modules.accounts.domain.user import User
    from khoailanggraph.modules.accounts.domain.user_session import UserSession
    from khoailanggraph.shared.types.clock import Clock


class AuthenticatedSession(NamedTuple):
    """A live session and the user it belongs to."""

    user: User
    user_session: UserSession


class SessionAuthentication:
    """Authenticates a request by the token of its session, and writes the last use of the
    session at most once per `touch_interval`."""

    def __init__(
        self,
        users: UserReadRepository,
        sessions: UserSessionRepository,
        *,
        tokens: SessionTokens,
        touch_interval: timedelta,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._tokens = tokens
        self._touch_interval = touch_interval
        self._clock = clock

    async def authenticate(self, token: str) -> AuthenticatedSession | None:
        """The user and the session of a token, when the session is live and the user may sign
        in; None otherwise."""
        now = self._clock()
        user_session = await self._sessions.live_by_token_hash(self._tokens.token_hash(token), now)
        if user_session is None:
            return None
        user = await self._users.by_id(user_session.user_id)
        if user is None or not user.may_sign_in():
            return None
        await self._sessions.touch(user_session.id, now, self._touch_interval)
        return AuthenticatedSession(user, user_session)
