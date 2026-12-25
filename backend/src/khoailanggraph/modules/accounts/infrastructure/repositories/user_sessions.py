"""The repository of the sign-in sessions over their table, in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select, update

from khoailanggraph.modules.accounts.domain.repositories import UserSessionRepository
from khoailanggraph.modules.accounts.domain.user_session import UserSession
from khoailanggraph.modules.accounts.infrastructure.tables import (
    SessionRow,
)
from khoailanggraph.shared.utc import assume_utc, assume_utc_or_none

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime, timedelta
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import UserId


def _session_of(row: SessionRow) -> UserSession:
    return UserSession(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        expires_at=assume_utc(row.expires_at),
        last_seen_at=assume_utc(row.last_seen_at),
        user_agent=row.user_agent,
        ip_address=row.ip_address,
        created_at=assume_utc(row.created_at),
        revoked_at=assume_utc_or_none(row.revoked_at),
    )


class SqlUserSessionRepository(UserSessionRepository):
    """The sessions, in the table of sessions."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, session_id: UUID) -> UserSession | None:
        """The session of an id; None when there is none."""
        row = await self._db.get(SessionRow, session_id)
        return None if row is None else _session_of(row)

    async def live_by_token_hash(self, token_hash: str, now: datetime) -> UserSession | None:
        """The live session of a token hash at `now`; None when there is none."""
        row = await self._db.scalar(
            select(SessionRow).where(
                SessionRow.token_hash == token_hash,
                SessionRow.revoked_at.is_(None),
                SessionRow.expires_at > now,
            )
        )
        return None if row is None else _session_of(row)

    async def live_of_user(self, user_id: UserId, now: datetime) -> Sequence[UserSession]:
        """The live sessions of a user at `now`, the most recently seen first."""
        rows = await self._db.scalars(
            select(SessionRow)
            .where(
                SessionRow.user_id == user_id,
                SessionRow.revoked_at.is_(None),
                SessionRow.expires_at > now,
            )
            .order_by(SessionRow.last_seen_at.desc())
        )
        return [_session_of(row) for row in rows]

    async def add(self, user_session: UserSession) -> None:
        """Keep a new session."""
        self._db.add(
            SessionRow(
                id=user_session.id,
                token_hash=user_session.token_hash,
                user_id=user_session.user_id,
                expires_at=user_session.expires_at,
                last_seen_at=user_session.last_seen_at,
                user_agent=user_session.user_agent,
                ip_address=user_session.ip_address,
                created_at=user_session.created_at,
                revoked_at=user_session.revoked_at,
            )
        )
        await self._db.flush()

    async def save(self, user_session: UserSession) -> None:
        """Write the times of a session that change after it opens."""
        row = await self._db.get_one(SessionRow, user_session.id)
        row.last_seen_at = user_session.last_seen_at
        row.revoked_at = user_session.revoked_at
        await self._db.flush()

    async def touch(self, session_id: UUID, now: datetime, interval: timedelta) -> None:
        """Write `now` as the last use of a session last used more than `interval` before."""
        # Compared in the database, where the time is stored, so the row is written only when the
        # last use is older than the interval. The row in memory is not refreshed.
        await self._db.execute(
            update(SessionRow)
            .where(SessionRow.id == session_id, SessionRow.last_seen_at < now - interval)
            .values(last_seen_at=now)
            .execution_options(synchronize_session=False)
        )

    async def revoke_by_token_hash(self, token_hash: str, now: datetime) -> bool:
        """Revoke the unrevoked session of a token hash; True when there was one."""
        result = await self._db.execute(
            update(SessionRow)
            .where(SessionRow.token_hash == token_hash, SessionRow.revoked_at.is_(None))
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
        return bool(getattr(result, "rowcount", 0))

    async def revoke_others(self, user_id: UserId, kept_id: UUID | None, now: datetime) -> None:
        """Revoke every unrevoked session of a user but `kept_id`."""
        statement = update(SessionRow).where(
            SessionRow.user_id == user_id, SessionRow.revoked_at.is_(None)
        )
        if kept_id is not None:
            statement = statement.where(SessionRow.id != kept_id)
        await self._db.execute(
            statement.values(revoked_at=now).execution_options(synchronize_session=False)
        )
