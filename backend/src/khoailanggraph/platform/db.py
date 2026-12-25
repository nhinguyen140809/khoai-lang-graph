"""Database engine, sessions and the declarative base (platform layer).

Dev defaults to SQLite (zero setup: a file under backend/data); production
points `DATABASE_URL` at PostgreSQL. Tests use per-engine URLs — a shared
async engine serves the API and the runner threads get *sync* engines on the
same database, so the workflow can write its steps, events and artifacts
from one thread while the API keeps reading (SQLite in WAL mode handles the
mix; the run executor serializes its own writes).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, override

from sqlalchemy import URL, Engine, MetaData, String, create_engine, event, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

    from sqlalchemy.engine import Dialect
    from sqlalchemy.engine.interfaces import DBAPIConnection

    from khoailanggraph.shared.settings import DatabaseSettings

SQLITE = "sqlite"
SQLITE_IN_MEMORY = ":memory:"
# One driver for the async and the sync engine.
POSTGRES_DRIVER = "postgresql+psycopg"
# The columns hold times in UTC without a zone. PostgreSQL turns a time with a zone into the zone of
# the connection before it stores it, so the connection is in UTC whatever the server is set to.
POSTGRES_CONNECT_ARGS = {"options": "-c timezone=utc"}

NAMING_CONVENTIONS = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class StrEnumType[E: StrEnum](TypeDecorator[E]):
    """A column that stores the value of a `StrEnum` as plain text and reads it back as the
    member. Writing a string that is not a value of the enum raises `ValueError`."""

    impl = String
    cache_ok = True

    def __init__(self, enum: type[E]) -> None:
        super().__init__()
        self.enum = enum

    @override
    def process_bind_param(self, value: E | str | None, dialect: Dialect) -> str | None:
        return None if value is None else self.enum(value).value

    @override
    def process_result_value(self, value: str | None, dialect: Dialect) -> E | None:
        return None if value is None else self.enum(value)


class Base(DeclarativeBase):
    """Every ORM model of the features inherits this base."""

    metadata = MetaData(naming_convention=NAMING_CONVENTIONS)


def _is_sqlite(settings: DatabaseSettings) -> bool:
    return make_url(settings.database_url).get_backend_name() == SQLITE


def async_database_url(settings: DatabaseSettings) -> str:
    """The URL rows travel over for the API layer (async drivers only).

    DATABASE_URL may leave the driver out (`sqlite:///...`, `postgresql://...`): the driver is
    chosen here.
    """
    url = make_url(settings.database_url)
    if not _is_sqlite(settings):
        return _with_driver(url, POSTGRES_DRIVER)
    if url.database and SQLITE_IN_MEMORY not in url.database:
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    return _with_driver(url, "sqlite+aiosqlite")


def _with_driver(url: URL, driver: str) -> str:
    return url.set(drivername=driver).render_as_string(hide_password=False)


def loggable_database_url(settings: DatabaseSettings) -> str:
    """The database URL with its password masked, safe to write to a log."""
    return make_url(settings.database_url).render_as_string(hide_password=True)


async def ensure_schema(engine: AsyncEngine) -> None:
    """Create every registered table that is missing (dev/test only).

    The lifespan calls this for a SQLite database outside production, which
    needs no migration step. PostgreSQL runs `alembic upgrade head` instead
    (backend/README).

    `create_all` checks each table on its own, so a database created by an
    older build gains the tables added since.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _connect_args(settings: DatabaseSettings) -> dict[str, str]:
    return {} if _is_sqlite(settings) else POSTGRES_CONNECT_ARGS


def creates_schema_at_start(settings: DatabaseSettings) -> bool:
    """Whether a development process makes the missing tables when it starts. Only SQLite does:
    the schema of a server database comes from its migrations alone."""
    return _is_sqlite(settings)


def sync_database_url(settings: DatabaseSettings) -> str:
    """The same database through the sync driver (workflow worker threads)."""
    driver = SQLITE if _is_sqlite(settings) else POSTGRES_DRIVER
    return _with_driver(make_url(settings.database_url), driver)


def _prepare_sqlite(engine: Engine) -> None:
    """Open each SQLite connection in WAL, for readers beside the one writer, with its foreign
    keys checked and a wait for the write lock."""

    def _set_pragmas(dbapi_connection: DBAPIConnection, _record: object) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    event.listen(engine, "connect", _set_pragmas)


def make_async_engine(settings: DatabaseSettings) -> AsyncEngine:
    """The process-wide async engine. A connection is tried before it is lent: one whose request
    was cancelled in the middle of a query can be dead."""
    engine = create_async_engine(
        async_database_url(settings),
        echo=False,
        pool_pre_ping=True,
        connect_args=_connect_args(settings),
    )
    if _is_sqlite(settings):
        _prepare_sqlite(engine.sync_engine)
    return engine


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Request/session factory for the API layer."""
    return async_sessionmaker(engine, expire_on_commit=False)


def make_sync_engine(settings: DatabaseSettings) -> Engine:
    """A sync engine on the same database, for the runner thread. A connection is tried before it
    is lent, since a database server can restart between two runs."""
    engine = create_engine(
        sync_database_url(settings),
        echo=False,
        pool_pre_ping=True,
        connect_args=_connect_args(settings),
    )
    if _is_sqlite(settings):
        _prepare_sqlite(engine)
    return engine


def open_sync_engine(settings: DatabaseSettings) -> Iterator[Engine]:
    """A sync engine for as long as a process runs, disposed when the process closes it."""
    engine = make_sync_engine(settings)
    try:
        yield engine
    finally:
        engine.dispose()


def make_sync_session_factory(engine: Engine) -> sessionmaker[Session]:
    """A Session factory bound to a sync engine (used by the executor)."""
    return sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """One committed-or-rolled-back session, for request handlers."""
    session = factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
