"""The results of the calls that the steps of runs kept, in a store of LangGraph opened once per
process beside the saver of the states: in memory, in a SQLite file of its own beside that of the
states, or in tables of its own in the Postgres database of the application. With the graph and
the saver, this is one of the places that import LangGraph."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from typing import TYPE_CHECKING

from langgraph.store.memory import InMemoryStore
from langgraph.store.postgres import PostgresStore
from langgraph.store.sqlite import SqliteStore
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import make_url

from khoailanggraph.modules.execution.application.walk.step_calls import CallResults
from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_savers import (
    POSTGRES_BACKEND_NAME,
    backend_for,
    one_setup_at_a_time,
    sqlite_file_beside,
)
from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_settings import (
    CheckpointBackend,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from langgraph.store.base import BaseStore

    from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_settings import (
        CheckpointSettings,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.settings.database import DatabaseSettings

# The tables that the store keeps in the database of the application, which the migrations of the
# application leave alone.
CALL_STORE_TABLES = frozenset({"store", "store_migrations", "store_vectors", "vector_migrations"})
# The first part of the namespace of every kept result.
CALLS_NAMESPACE = "step_calls"
# The field of a kept item that holds the result.
RESULT_FIELD = "result"
# What the name of the SQLite file of the store adds to the name of the file of the application: a
# file of its own, so that its writes never wait for those of the saver.
SQLITE_FILE_SUFFIX = ".calls"
# How many items of a run are read at a time to forget them.
FORGET_PAGE_SIZE = 100


class StoreCallResults(CallResults):
    """See the port: the results of a step under the namespace of its run and its key. The walks
    of the process and the parallel calls of a turn share the one connection of the store, so
    each use of it holds a lock."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store
        self._lock = threading.Lock()

    def kept(self, run_id: RunId, step_seq: int, call_key: str) -> str | None:
        """See the port."""
        with self._lock:
            item = self._store.get(_step_namespace(run_id, step_seq), call_key)
        if item is None:
            return None
        result = item.value.get(RESULT_FIELD)
        return result if isinstance(result, str) else None

    def keep(self, run_id: RunId, step_seq: int, call_key: str, result: str) -> None:
        """See the port."""
        with self._lock:
            self._store.put(_step_namespace(run_id, step_seq), call_key, {RESULT_FIELD: result})

    def forget(self, run_id: RunId) -> None:
        """See the port."""
        prefix = (CALLS_NAMESPACE, str(run_id))
        with self._lock:
            while items := self._store.search(prefix, limit=FORGET_PAGE_SIZE):
                for item in items:
                    self._store.delete(item.namespace, item.key)


def _step_namespace(run_id: RunId, step_seq: int) -> tuple[str, ...]:
    return (CALLS_NAMESPACE, str(run_id), str(step_seq))


def open_call_results(
    settings: CheckpointSettings, database: DatabaseSettings
) -> Generator[CallResults]:
    """The store of the process, with its tables made, in the backend of the saver of the states;
    closed when the process lets it go."""
    url = make_url(database.database_url)
    backend = backend_for(settings, url)
    if backend is CheckpointBackend.MEMORY:
        yield StoreCallResults(InMemoryStore())
        return
    if backend is CheckpointBackend.SQLITE:
        file = sqlite_file_beside(url, SQLITE_FILE_SUFFIX)
        file.parent.mkdir(parents=True, exist_ok=True)
        # The walks of runs run on threads of their own, which take turns on the connection. The
        # store begins each transaction itself, so the connection commits nothing on its own.
        connection_of_store = sqlite3.connect(file, check_same_thread=False, isolation_level=None)
        with closing(connection_of_store) as connection:
            store = SqliteStore(connection)
            store.setup()
            yield StoreCallResults(store)
        return
    conninfo = url.set(drivername=POSTGRES_BACKEND_NAME).render_as_string(hide_password=False)
    with Connection.connect(
        conninfo, autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as postgres_connection:
        postgres_store = PostgresStore(postgres_connection)
        with one_setup_at_a_time(postgres_connection):
            postgres_store.setup()
        yield StoreCallResults(postgres_store)
