"""Alembic environment: applies the registered models of the platform."""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Make `khoailanggraph` importable when alembic runs from the backend dir.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from khoailanggraph.composition import table_registry  # noqa: F401 - registers tables
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.execution.adapters import CALL_STORE_TABLES, CHECKPOINT_TABLES
from khoailanggraph.shared.database.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
# What alembic calls a table when it asks whether to compare an object.
TABLE = "table"


def _ours(name: str | None, type_: str, _parents: object) -> bool:
    """The tables of the application, without those that the saver of the walks and the store of
    the calls of their steps keep in the same Postgres database and make themselves."""
    return not (type_ == TABLE and name in CHECKPOINT_TABLES | CALL_STORE_TABLES)


def _database_url() -> str:
    """The sync database URL of this environment (SQLite in dev)."""
    from khoailanggraph.shared.database.db import sync_database_url

    return sync_database_url(get_settings().database)


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
        include_name=_ours,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            include_name=_ours,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
