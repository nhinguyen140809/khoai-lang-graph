"""The last use of a session is written at most once per interval, not on every request."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.features.me import schemas, service
from khoailanggraph.features.me.models import SessionRow
from khoailanggraph.platform.db import ensure_schema, make_async_engine, make_session_factory
from khoailanggraph.settings import DatabaseSettings

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    import pytest
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

START = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


async def _last_seen(factory: async_sessionmaker[AsyncSession], session_id: UUID) -> datetime:
    async with factory() as session:
        seen = await session.scalar(
            select(SessionRow.last_seen_at).where(SessionRow.id == session_id)
        )
    assert seen is not None
    return seen.replace(tzinfo=UTC) if seen.tzinfo is None else seen


async def test_a_session_used_again_soon_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = make_async_engine(
        DatabaseSettings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    )
    await ensure_schema(engine)
    factory = make_session_factory(engine)
    try:
        monkeypatch.setattr(service, "utcnow", lambda: START)
        async with factory() as session:
            user = await service.register(
                session,
                schemas.RegisterBody(
                    email="ada@example.com", password="long enough", display_name="Ada"
                ),
            )
            row, token = await service.open_session(session, user, timedelta(days=30))
            row.last_seen_at = START
            await session.commit()
            session_id = row.id

        async def use_at(minutes: int) -> datetime:
            monkeypatch.setattr(service, "utcnow", lambda: START + timedelta(minutes=minutes))
            async with factory() as session:
                assert (
                    await service.user_by_session_token(
                        session, token, touch_interval=timedelta(minutes=5)
                    )
                    is not None
                )
                await session.commit()
            return await _last_seen(factory, session_id)

        assert await use_at(1) == START
        assert await use_at(4) == START
        assert await use_at(6) == START + timedelta(minutes=6)
    finally:
        await engine.dispose()
