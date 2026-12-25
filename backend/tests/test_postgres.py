"""What holds on PostgreSQL alone; skipped when the tests run on SQLite."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from khoailanggraph.shared.database.db import make_async_engine, make_sync_engine
from khoailanggraph.shared.settings import DatabaseSettings
from support.postgres import SERVER_VARIABLE, database_for_test, server_url

pytestmark = pytest.mark.skipif(server_url() is None, reason=f"needs {SERVER_VARIABLE}")

NOON = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings() -> DatabaseSettings:
    """A database whose server is set to a zone that is not UTC."""
    settings = DatabaseSettings(database_url=database_for_test("zone"))
    engine = make_sync_engine(settings)
    with engine.begin() as connection:
        name = connection.scalar(sa.text("SELECT current_database()"))
        connection.execute(sa.text(f"ALTER DATABASE \"{name}\" SET timezone = 'Asia/Ho_Chi_Minh'"))
    engine.dispose()
    return settings


STORED = sa.select(sa.cast(sa.literal(NOON, sa.DateTime(timezone=True)), sa.DateTime()))


def test_a_time_is_stored_in_utc_by_the_engine_of_the_runs(settings: DatabaseSettings) -> None:
    engine = make_sync_engine(settings)
    with engine.connect() as connection:
        assert connection.scalar(STORED) == NOON.replace(tzinfo=None)
    engine.dispose()


async def test_a_time_is_stored_in_utc_by_the_engine_of_the_api(settings: DatabaseSettings) -> None:
    engine = make_async_engine(settings)
    async with engine.connect() as connection:
        assert await connection.scalar(STORED) == NOON.replace(tzinfo=None)
    await engine.dispose()
