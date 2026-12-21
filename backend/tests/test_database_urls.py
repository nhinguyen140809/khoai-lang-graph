"""The database URL as written to a log: never with its password."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from khoailanggraph.platform.db import loggable_database_url
from khoailanggraph.settings import DatabaseSettings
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
        "postgresql+asyncpg://app:s3cret@db.internal:5432/khoai",
        "postgresql+asyncpg://app:***@db.internal:5432/khoai",
    ),
    UrlCase(
        "a URL without a password is unchanged",
        "postgresql+asyncpg://app@db.internal/khoai",
        "postgresql+asyncpg://app@db.internal/khoai",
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
