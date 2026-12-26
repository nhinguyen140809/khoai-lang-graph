"""The signed-in user of a session token, read from the accounts for every request."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.application.auth.session_authentication import (
    SessionAuthentication,
)
from khoailanggraph.modules.accounts.infrastructure.credentials.hashing import SESSION_TOKENS
from khoailanggraph.modules.accounts.infrastructure.repositories.user_sessions import (
    SqlUserSessionRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.users import SqlUserRepository
from khoailanggraph.shared.http.session.session_reading import SessionReader
from khoailanggraph.shared.http.state.request_state import SignedInUser
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from datetime import timedelta

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class AccountSessionReader(SessionReader):
    """Finds the user of a live session in a transaction of its own, and writes the last use of
    the session at most once per `touch_interval`."""

    def __init__(
        self, open_session: async_sessionmaker[AsyncSession], touch_interval: timedelta
    ) -> None:
        self._open_session = open_session
        self._touch_interval = touch_interval

    async def signed_in_user(self, token: str) -> SignedInUser | None:
        """The user and the session of a token; None when the session is not live or the user
        may not sign in."""
        async with self._open_session() as db:
            authentication = SessionAuthentication(
                SqlUserRepository(db),
                SqlUserSessionRepository(db),
                tokens=SESSION_TOKENS,
                touch_interval=self._touch_interval,
                clock=utcnow,
            )
            authenticated = await authentication.authenticate(token)
            if authenticated is None:
                return None
            await db.commit()
        return SignedInUser(id=authenticated.user.id, session_id=authenticated.user_session.id)
