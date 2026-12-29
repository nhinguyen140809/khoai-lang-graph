"""The calls that the steps of a run kept for a rerun: a walk that waits for the user keeps them for
the step that its answer resumes, and a walk that ends, or a cancel of the waiting run, forgets
them."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from dependency_injector import providers

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.execution.application.walk.step_calls import CallResults
from support.api_runs import app, client, open_thread, send_task

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

    from khoailanggraph.shared.kernel.aggregate_ids import RunId

__all__ = ["app", "client"]


class FakeCallResults(CallResults):
    """Keeps nothing and counts the runs whose calls were forgotten."""

    def __init__(self) -> None:
        self.forgotten: list[str] = []

    def kept(self, run_id: RunId, step_seq: int, call_key: str) -> str | None:
        return None

    def keep(self, run_id: RunId, step_seq: int, call_key: str, result: str) -> None:
        return None

    def forget(self, run_id: RunId) -> None:
        self.forgotten.append(str(run_id))


def _faked(app: FastAPI) -> FakeCallResults:
    results = FakeCallResults()
    container_of(app).call_results.override(providers.Object(results))
    return results


async def test_a_walk_that_waits_for_the_user_keeps_the_calls_of_its_run(
    client: AsyncClient, app: FastAPI
) -> None:
    results = _faked(app)

    run = (await send_task(client, await open_thread(client), ["checkpoint_personas"]))["run"]

    assert run["status"] == "interrupted"
    assert run["id"] not in results.forgotten


async def test_a_walk_that_ends_forgets_the_calls_of_its_run(
    client: AsyncClient, app: FastAPI
) -> None:
    results = _faked(app)

    run = (await send_task(client, await open_thread(client), []))["run"]

    assert run["status"] == "succeeded"
    assert results.forgotten == [run["id"]]


async def test_a_cancel_of_a_run_that_waits_for_the_user_forgets_the_calls_of_its_run(
    client: AsyncClient, app: FastAPI
) -> None:
    results = _faked(app)
    run = (await send_task(client, await open_thread(client), ["checkpoint_personas"]))["run"]

    cancelled = await client.post(f"/runs/{run['id']}/cancel")

    assert cancelled.status_code == HTTPStatus.ACCEPTED
    assert results.forgotten == [run["id"]]
