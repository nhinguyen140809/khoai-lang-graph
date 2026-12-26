"""The last use of a session is written at most once per interval, not on every request."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.accounts.application.auth.account_creation import AccountCreation
from khoailanggraph.modules.accounts.application.auth.password_sign_in import (
    PasswordCredentials,
    PasswordSignInMethod,
)
from khoailanggraph.modules.accounts.application.auth.registration import PasswordRegistration
from khoailanggraph.modules.accounts.application.auth.session_authentication import (
    SessionAuthentication,
)
from khoailanggraph.modules.accounts.application.auth.sign_in import SignIn
from khoailanggraph.modules.accounts.application.auth.user_sessions import (
    SessionClient,
    UserSessions,
)
from khoailanggraph.modules.accounts.domain.password_rules import PasswordRules
from khoailanggraph.modules.accounts.infrastructure.credentials.hashing import (
    PASSWORD_HASHER,
    PASSWORD_VERIFIER,
    SESSION_TOKENS,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.user_sessions import (
    SqlUserSessionRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.user_settings import (
    SqlUserSettingsRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.users import SqlUserRepository
from khoailanggraph.modules.accounts.infrastructure.tables import SessionRow
from khoailanggraph.shared.database.db import ensure_schema, make_async_engine, make_session_factory
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.settings import DatabaseSettings

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

START = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
INTERVAL = timedelta(minutes=5)


async def _last_seen(factory: async_sessionmaker[AsyncSession]) -> datetime:
    async with factory() as session:
        seen = await session.scalar(select(SessionRow.last_seen_at))
    assert isinstance(seen, datetime)
    return seen.replace(tzinfo=UTC) if seen.tzinfo is None else seen


async def test_a_session_used_again_soon_is_not_written(tmp_path: Path) -> None:
    engine = make_async_engine(
        DatabaseSettings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    )
    await ensure_schema(engine)
    factory = make_session_factory(engine)
    try:
        async with factory() as session:
            users = SqlUserRepository(session)
            registration = PasswordRegistration(
                users,
                AccountCreation(
                    users, SqlUserSettingsRepository(session), clock=lambda: START, new_id=new_id
                ),
                passwords=PASSWORD_HASHER,
                rules=PasswordRules(min_length=8),
            )
            sessions = UserSessions(
                SqlUserSessionRepository(session),
                tokens=SESSION_TOKENS,
                lifetime=timedelta(days=30),
                clock=lambda: START,
                new_id=new_id,
            )
            sign_in = SignIn(users, sessions, clock=lambda: START)
            await registration.register("ada@example.com", "long enough", "Ada")
            token = await sign_in.sign_in(
                PasswordSignInMethod(users, PASSWORD_VERIFIER),
                PasswordCredentials(email="ada@example.com", password="long enough"),
                SessionClient(),
            )
            await session.commit()

        async def use_at(minutes: int) -> datetime:
            async with factory() as session:
                authentication = SessionAuthentication(
                    SqlUserRepository(session),
                    SqlUserSessionRepository(session),
                    tokens=SESSION_TOKENS,
                    touch_interval=INTERVAL,
                    clock=lambda: START + timedelta(minutes=minutes),
                )
                assert await authentication.authenticate(token) is not None
                await session.commit()
            return await _last_seen(factory)

        assert await use_at(1) == START
        assert await use_at(4) == START
        assert await use_at(6) == START + timedelta(minutes=6)
    finally:
        await engine.dispose()
