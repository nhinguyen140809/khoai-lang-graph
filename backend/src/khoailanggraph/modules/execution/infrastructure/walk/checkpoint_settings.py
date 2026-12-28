"""Where the walks of runs keep the states of their runs."""

from __future__ import annotations

from enum import StrEnum

from khoailanggraph.shared.settings.env import EnvSettings


class CheckpointBackend(StrEnum):
    """The store of the states that the walks keep."""

    # In the process: lost when it stops, for tests and a database in memory.
    MEMORY = "memory"
    # A SQLite file beside the SQLite file of the application.
    SQLITE = "sqlite"
    # Tables of their own in the Postgres database of the application.
    POSTGRES = "postgres"


class CheckpointSettings(EnvSettings):
    """Where the walks of runs keep the states of their runs."""

    # None keeps them with the database of the application: beside its SQLite file, in its
    # Postgres database, or in memory when the database is in memory.
    checkpoint_backend: CheckpointBackend | None = None
