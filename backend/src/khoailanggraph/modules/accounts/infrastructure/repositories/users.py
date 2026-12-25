"""The repository of the users over their table, in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.accounts.domain.repositories import SyncUserRepository, UserRepository
from khoailanggraph.modules.accounts.domain.user import User
from khoailanggraph.modules.accounts.infrastructure.tables import (
    UserRow,
)
from khoailanggraph.shared.utc import assume_utc, assume_utc_or_none

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import UserId


def _user_of(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        display_name=row.display_name,
        avatar_url=row.avatar_url,
        role=row.role,
        status=row.status,
        email_verified_at=assume_utc_or_none(row.email_verified_at),
        last_login_at=assume_utc_or_none(row.last_login_at),
        monthly_budget_usd=row.monthly_budget_usd,
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
        deleted_at=assume_utc_or_none(row.deleted_at),
    )


def _write_user(row: UserRow, user: User) -> None:
    row.email = user.email
    row.password_hash = user.password_hash
    row.display_name = user.display_name
    row.avatar_url = user.avatar_url
    row.role = user.role
    row.status = user.status
    row.email_verified_at = user.email_verified_at
    row.last_login_at = user.last_login_at
    row.monthly_budget_usd = user.monthly_budget_usd
    row.created_at = user.created_at
    row.updated_at = user.updated_at
    row.deleted_at = user.deleted_at


class SqlUserRepository(UserRepository):
    """The users, in the table of users."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, user_id: UserId) -> User | None:
        """The user of an id; None when there is none."""
        row = await self._db.get(UserRow, user_id)
        return None if row is None else _user_of(row)

    async def by_email(self, email: str) -> User | None:
        """The user of a normalized email address; None when there is none."""
        row = await self._db.scalar(select(UserRow).where(UserRow.email == email))
        return None if row is None else _user_of(row)

    async def add(self, user: User) -> None:
        """Keep a new user."""
        row = UserRow(id=user.id)
        _write_user(row, user)
        self._db.add(row)
        await self._db.flush()

    async def save(self, user: User) -> None:
        """Write the fields of a user."""
        row = await self._db.get_one(UserRow, user.id)
        _write_user(row, user)
        await self._db.flush()


class SyncSqlUserRepository(SyncUserRepository):
    """The users in the `users` table, for a caller that does not await."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def by_id(self, user_id: UserId) -> User | None:
        """The user with this id, deleted or not; None when there is none."""
        row = self._db.get(UserRow, user_id)
        return None if row is None else _user_of(row)
