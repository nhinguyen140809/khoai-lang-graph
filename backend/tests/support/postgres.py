"""Run the tests on PostgreSQL: with TEST_POSTGRES_URL set, each database a test names in its
settings becomes a PostgreSQL database of its own, made from one that holds the migrated schema.

    TEST_POSTGRES_URL=postgresql://khoai:khoai@localhost:5432/postgres uv run pytest
"""

from __future__ import annotations

import atexit
import os
from functools import lru_cache
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.shared.database.db import POSTGRES_DRIVER
from khoailanggraph.shared.settings import BACKEND_DIR

SERVER_VARIABLE = "TEST_POSTGRES_URL"
# Each process of tests names its databases with its own id, so that several run side by side.
PREFIX = "khoai_test"


def server_url() -> sa.URL | None:
    """The PostgreSQL server of the tests, None when they run on SQLite."""
    value = os.environ.get(SERVER_VARIABLE)
    return sa.make_url(value).set(drivername=POSTGRES_DRIVER) if value else None


def alembic_config() -> Config:
    """The configuration of the migrations, with paths that hold from any directory."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(Path(BACKEND_DIR) / "migrations"))
    return config


def create_database(server: sa.URL, name: str, template: str | None = None) -> str:
    """Make an empty database, or a copy of `template`, in place of one of that name."""
    engine = sa.create_engine(server, isolation_level="AUTOCOMMIT", poolclass=sa.NullPool)
    with engine.connect() as connection:
        connection.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        copied = f' TEMPLATE "{template}"' if template else ""
        connection.execute(sa.text(f'CREATE DATABASE "{name}"{copied}'))
    return server.set(database=name).render_as_string(hide_password=False)


def _migrated_template(server: sa.URL) -> str:
    """A database at the last migration, made once for each process of tests."""
    name = f"{PREFIX}_template_{os.getpid()}"
    url = create_database(server, name)
    before = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_config(), "head")
    finally:
        os.environ.pop("DATABASE_URL")
        if before is not None:
            os.environ["DATABASE_URL"] = before
        get_settings.cache_clear()
    return name


def drop_databases(server: sa.URL, names: list[str]) -> None:
    """Remove databases; one that does not exist is passed over."""
    engine = sa.create_engine(server, isolation_level="AUTOCOMMIT", poolclass=sa.NullPool)
    with engine.connect() as connection:
        for name in names:
            connection.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


class _Databases:
    """The databases of the test that runs now; those of the test before it are dropped."""

    def __init__(self, server: sa.URL) -> None:
        self.server = server
        self.test = ""
        self.urls: dict[str, str] = {}
        self.names: list[str] = []
        self.template = _migrated_template(server)
        atexit.register(lambda: drop_databases(server, [*self.names, self.template]))

    def url_of(self, test: str, named: str) -> str:
        if test != self.test:
            drop_databases(self.server, self.names)
            self.test, self.urls, self.names = test, {}, []
        if named not in self.urls:
            name = f"{PREFIX}_{os.getpid()}_{len(self.names)}"
            self.urls[named] = create_database(self.server, name, self.template)
            self.names.append(name)
        return self.urls[named]


@lru_cache
def _databases(server: sa.URL) -> _Databases:
    return _Databases(server)


def database_for_test(named: str) -> str:
    """The database to use where a test names `named`: the same one for the same name within a
    test, so that a test can open its database twice."""
    server = server_url()
    if server is None:
        return named
    test = os.environ.get("PYTEST_CURRENT_TEST", "").rpartition(" ")[0]
    return _databases(server).url_of(test, named)
