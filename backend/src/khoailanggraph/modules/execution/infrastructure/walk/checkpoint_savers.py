"""The saver of the states that the walks keep, opened once per process by its factory for the
backend that the settings name, and closed with the process."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import make_url

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_settings import (
    CheckpointBackend,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from langgraph.checkpoint.base import BaseCheckpointSaver
    from sqlalchemy import URL

    from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_settings import (
        CheckpointSettings,
    )
    from khoailanggraph.shared.settings.database import DatabaseSettings

# The tables that the saver keeps in the Postgres database of the application, which the
# migrations of the application leave alone.
CHECKPOINT_TABLES = frozenset(
    {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}
)
# What the name of the SQLite file of the states adds to the name of the file of the application.
SQLITE_FILE_SUFFIX = ".checkpoints"
# The backend of a database URL of Postgres, whatever its driver.
POSTGRES_BACKEND_NAME = "postgresql"
_IN_MEMORY_DATABASES = frozenset({None, "", ":memory:"})


def backend_for(settings: CheckpointSettings, database_url: URL) -> CheckpointBackend:
    """The backend that the settings name, else the one that goes with the database."""
    if settings.checkpoint_backend is not None:
        return settings.checkpoint_backend
    if database_url.get_backend_name() == POSTGRES_BACKEND_NAME:
        return CheckpointBackend.POSTGRES
    if database_url.database in _IN_MEMORY_DATABASES:
        return CheckpointBackend.MEMORY
    return CheckpointBackend.SQLITE


def state_serializer() -> JsonPlusSerializer:
    """The serializer of the states: it reads back the enum classes of the state, and no other
    class of the application."""
    kept = sorted(workflow.STATE_ENUMS, key=lambda kind: kind.__qualname__)
    return JsonPlusSerializer(
        allowed_msgpack_modules=[(kind.__module__, kind.__name__) for kind in kept]
    )


def sqlite_file_beside(database_url: URL, suffix: str = SQLITE_FILE_SUFFIX) -> Path:
    """A SQLite file beside the SQLite file of the application, its name with `suffix` added: by
    default the file of the states."""
    application_file = Path(str(database_url.database))
    return application_file.with_name(f"{application_file.stem}{suffix}{application_file.suffix}")


class CheckpointSaverFactory:
    """Opens the saver of the process for the backend that the settings name: in memory, in a
    SQLite file beside the file of the application, or in the Postgres database of the
    application."""

    def __init__(self, settings: CheckpointSettings, database: DatabaseSettings) -> None:
        self._settings = settings
        self._database = database

    def open(self) -> Generator[BaseCheckpointSaver[str]]:
        """The saver of the process, with its tables made; closed when the process lets it go."""
        url = make_url(self._database.database_url)
        backend = backend_for(self._settings, url)
        if backend is CheckpointBackend.MEMORY:
            yield InMemorySaver(serde=state_serializer())
            return
        if backend is CheckpointBackend.SQLITE:
            yield from _sqlite_saver(sqlite_file_beside(url))
            return
        yield from _postgres_saver(url)


def _sqlite_saver(file: Path) -> Generator[BaseCheckpointSaver[str]]:
    file.parent.mkdir(parents=True, exist_ok=True)
    # The walks of runs run on threads of their own; the saver locks the connection.
    with closing(sqlite3.connect(file, check_same_thread=False)) as connection:
        saver = SqliteSaver(connection, serde=state_serializer())
        saver.setup()
        yield saver


def _postgres_saver(url: URL) -> Generator[BaseCheckpointSaver[str]]:
    conninfo = url.set(drivername=POSTGRES_BACKEND_NAME).render_as_string(hide_password=False)
    # One connection, which the saver locks for each read and write of the walks of the process.
    with Connection.connect(
        conninfo, autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as postgres_connection:
        postgres_saver = PostgresSaver(postgres_connection, serde=state_serializer())
        postgres_saver.setup()
        yield postgres_saver
