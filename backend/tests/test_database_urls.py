"""The URLs of the database: the driver each engine uses, and the one written to a log, which never
shows its password."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from khoailanggraph.shared.database.db import (
    async_database_url,
    loggable_database_url,
    sync_database_url,
)
from khoailanggraph.shared.settings import DatabaseSettings
from support.params import as_params


@dataclass(frozen=True)
class UrlCase:
    name: str
    url: str
    logged: str
    pending: str | None = None


CASES = [
    UrlCase(
        "a server URL hides its password",
        "postgresql+psycopg://app:s3cret@db.internal:5432/khoai",
        "postgresql+psycopg://app:***@db.internal:5432/khoai",
    ),
    UrlCase(
        "a URL without a password is unchanged",
        "postgresql+psycopg://app@db.internal/khoai",
        "postgresql+psycopg://app@db.internal/khoai",
    ),
    UrlCase(
        "a SQLite file keeps its path",
        "sqlite+aiosqlite:////tmp/khoai.db",
        "sqlite+aiosqlite:////tmp/khoai.db",
    ),
]


@pytest.mark.parametrize("case", as_params(CASES))
def test_the_logged_database_url_never_shows_the_password(case: UrlCase) -> None:
    logged = loggable_database_url(DatabaseSettings(database_url=case.url))
    assert logged == case.logged
    assert "s3cret" not in logged


@dataclass(frozen=True)
class DriverCase:
    name: str
    url: str
    for_async: str
    for_sync: str
    pending: str | None = None


DRIVERS = [
    DriverCase(
        "a PostgreSQL URL without a driver",
        "postgresql://app:s3cret@db/khoai",
        "postgresql+psycopg://app:s3cret@db/khoai",
        "postgresql+psycopg://app:s3cret@db/khoai",
    ),
    DriverCase(
        "a SQLite URL without a driver",
        "sqlite:///khoai.db",
        "sqlite+aiosqlite:///khoai.db",
        "sqlite:///khoai.db",
    ),
    DriverCase(
        "a SQLite URL with the async driver",
        "sqlite+aiosqlite:///khoai.db",
        "sqlite+aiosqlite:///khoai.db",
        "sqlite:///khoai.db",
    ),
]


@pytest.mark.parametrize("case", as_params(DRIVERS))
def test_each_engine_gets_the_driver_it_needs(case: DriverCase) -> None:
    settings = DatabaseSettings(database_url=case.url)
    assert async_database_url(settings) == case.for_async
    assert sync_database_url(settings) == case.for_sync
