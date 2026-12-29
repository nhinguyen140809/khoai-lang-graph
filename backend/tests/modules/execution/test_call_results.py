"""The store of the calls that the steps of runs keep for a rerun: each step finds only its own
results, and a run that its walk ended forgets all of them."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

import pytest
from langgraph.store.memory import InMemoryStore
from langgraph.store.sqlite import SqliteStore

from khoailanggraph.modules.execution.infrastructure.walk.call_results import (
    FORGET_PAGE_SIZE,
    StoreCallResults,
)
from support.named_ids import run_id_of

if TYPE_CHECKING:
    from collections.abc import Iterator

    from langgraph.store.base import BaseStore

RUN_ID = run_id_of("run")
OTHER_RUN_ID = run_id_of("other run")


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest) -> Iterator[BaseStore]:
    if request.param == "memory":
        yield InMemoryStore()
        return
    with closing(
        sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
    ) as connection:
        sqlite_store = SqliteStore(connection)
        sqlite_store.setup()
        yield sqlite_store


def test_a_step_finds_the_result_that_it_kept(store: BaseStore) -> None:
    results = StoreCallResults(store)

    results.keep(RUN_ID, 3, "call", "answer")

    assert results.kept(RUN_ID, 3, "call") == "answer"


def test_a_step_does_not_find_the_results_of_another_step_or_run(store: BaseStore) -> None:
    results = StoreCallResults(store)

    results.keep(RUN_ID, 3, "call", "answer")

    assert results.kept(RUN_ID, 4, "call") is None
    assert results.kept(OTHER_RUN_ID, 3, "call") is None


def test_a_run_forgets_every_result_of_its_steps_and_only_its_own(store: BaseStore) -> None:
    results = StoreCallResults(store)
    for index in range(FORGET_PAGE_SIZE + 1):
        results.keep(RUN_ID, index % 3, f"call-{index}", "answer")
    results.keep(OTHER_RUN_ID, 0, "call-0", "kept")

    results.forget(RUN_ID)

    assert all(results.kept(RUN_ID, index % 3, f"call-{index}") is None for index in range(4))
    assert results.kept(OTHER_RUN_ID, 0, "call-0") == "kept"
