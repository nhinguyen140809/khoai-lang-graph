"""The sessions of the users: opening one after a sign-in, listing and revoking them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.modules.accounts.domain.user_session import UserSession
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import timedelta
    from uuid import UUID

    from khoailanggraph.modules.accounts.application.ports import SessionTokens
    from khoailanggraph.modules.accounts.domain.repositories import UserSessionRepository
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource


@dataclass(frozen=True, slots=True)
class SessionClient:
    """What the request that opens a session says of the browser it comes from."""

    user_agent: str | None = None
    ip_address: str | None = None


class UserSessions:
    """The sessions of the users, whichever sign-in method opened them. Only the hash of a token
    is kept."""

    def __init__(
        self,
        sessions: UserSessionRepository,
        *,
        tokens: SessionTokens,
        lifetime: timedelta,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._sessions = sessions
        self._tokens = tokens
        self._lifetime = lifetime
        self._clock = clock
        self._new_id = new_id

    async def open_session(self, user_id: UserId, client: SessionClient) -> str:
        """Open a session for the user and return its raw token, which only the browser keeps."""
        now = self._clock()
        token = self._tokens.new_token()
        await self._sessions.add(
            UserSession(
                id=self._new_id(),
                user_id=user_id,
                token_hash=self._tokens.token_hash(token),
                expires_at=now + self._lifetime,
                last_seen_at=now,
                user_agent=client.user_agent,
                ip_address=client.ip_address,
                created_at=now,
                revoked_at=None,
            )
        )
        return token

    async def close_session(self, token: str) -> bool:
        """Revoke the session of a token; True when one was open."""
        now = self._clock()
        user_session = await self._sessions.live_by_token_hash(self._tokens.token_hash(token), now)
        if user_session is None:
            return False
        user_session.revoke(now)
        await self._sessions.save(user_session)
        return True

    async def live_sessions(self, user_id: UserId) -> Sequence[UserSession]:
        """The sessions of the user that are neither revoked nor expired, the most recently seen
        first."""
        return await self._sessions.live_of_user(user_id, self._clock())

    async def revoke_session(self, user_id: UserId, session_id: UUID) -> None:
        """Revoke one live session of the user; any other id raises `not_found`."""
        now = self._clock()
        user_session = await self._sessions.by_id(session_id)
        if user_session is None or user_session.user_id != user_id:
            raise not_found(messages.SESSION_NOT_FOUND)
        user_session.revoke(now)
        await self._sessions.save(user_session)

    async def revoke_others(self, user_id: UserId, kept_id: UUID | None) -> None:
        """Revoke every live session of the user but `kept_id`."""
        now = self._clock()
        for user_session in await self._sessions.live_of_user(user_id, now):
            if user_session.id != kept_id:
                user_session.revoke(now)
                await self._sessions.save(user_session)
