"""How a run walks, stops for the user, goes on with the answer, is cancelled and is retried, over
the API, with a scripted graph in place of a graph library."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from dependency_injector import providers

from khoailanggraph.composition.container import container_of
from khoailanggraph.main import app_resources, create_app
from khoailanggraph.modules.workflow import DecisionRequest, latest_definition
from khoailanggraph.modules.workflow.requirements_graph.step.review import checkpoint_review
from khoailanggraph.shared.kernel.node_id import NodeId
from support.api_runs import (
    DATABASE_FILE,
    client,
    open_thread,
    pending_interrupt,
    resume_run,
    send_task,
)
from support.scripted_graphs import FakeScriptedWalkGraphs, ScriptedStep
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from fastapi import FastAPI
    from httpx import AsyncClient

ROUTER, PLANNER = NodeId("intent_router"), NodeId("planner")
REVIEW, BACKLOG = NodeId("checkpoint_spec"), NodeId("backlog_manager")

__all__ = ["client"]


def _review_request() -> DecisionRequest:
    """What the review of the specification asks, in the words of the definition."""
    review = checkpoint_review(latest_definition().graph.nodes()[REVIEW], None)
    return DecisionRequest(
        node=REVIEW,
        prompt=review["prompt"],
        options=[dict(option) for option in review["options"]],
        questions=[],
        review_artifacts=[],
    )


@pytest.fixture
def graphs() -> FakeScriptedWalkGraphs:
    """Four steps, of which the third asks the user."""
    return FakeScriptedWalkGraphs(
        steps=[
            ScriptedStep(ROUTER),
            ScriptedStep(PLANNER),
            ScriptedStep(REVIEW, asks=_review_request()),
            ScriptedStep(BACKLOG),
        ]
    )


@pytest.fixture
async def app(tmp_path: Path, graphs: FakeScriptedWalkGraphs) -> AsyncIterator[FastAPI]:
    """The app over a database of its own, whose runs walk the scripted graph."""
    settings = make_settings(database_url=f"sqlite+aiosqlite:///{tmp_path / DATABASE_FILE}")
    application = create_app(settings)
    container_of(application).workflow_graphs.override(providers.Object(graphs))
    async with app_resources(application):
        yield application


async def _run(client: AsyncClient, run_id: str) -> dict[str, Any]:
    return dict((await client.get(f"/runs/{run_id}")).json())


async def _steps(client: AsyncClient, run_id: str) -> list[tuple[str, str]]:
    items = (await client.get(f"/runs/{run_id}/steps")).json()["items"]
    return [(step["node"], step["status"]) for step in items]


async def _walked_to_its_end(client: AsyncClient, thread_id: str) -> str:
    """Start a run in the thread and answer its review; returns the id of the run."""
    run_id = str((await send_task(client, thread_id, [str(REVIEW)]))["run"]["id"])
    await resume_run(client, run_id, await pending_interrupt(client, run_id), option="ok")
    return run_id


async def test_a_step_that_asks_waits_and_goes_on_with_the_answer(
    client: AsyncClient, graphs: FakeScriptedWalkGraphs
) -> None:
    thread_id = await open_thread(client)
    run_id = (await send_task(client, thread_id, [str(REVIEW)]))["run"]["id"]

    assert (await _run(client, run_id))["status"] == "interrupted"
    assert (await _steps(client, run_id))[-1] == (REVIEW, "waiting")

    review = await pending_interrupt(client, run_id)
    answered = await resume_run(client, run_id, review, option="ok")

    assert answered.status_code == 202, answered.text
    assert (await _run(client, run_id))["status"] == "succeeded"
    assert await _steps(client, run_id) == [
        (ROUTER, "succeeded"),
        (PLANNER, "succeeded"),
        (REVIEW, "succeeded"),
        (BACKLOG, "succeeded"),
    ]
    assert [call.method for call in graphs.calls] == ["start", "resume"]


async def test_each_step_that_ended_names_the_state_that_it_ended_with(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    run_id = await _walked_to_its_end(client, thread_id)
    steps = (await client.get(f"/runs/{run_id}/steps")).json()["items"]

    states = [await client.get(f"/runs/{run_id}/steps/{step['id']}/state") for step in steps]

    assert [state.status_code for state in states] == [200] * len(steps)
    assert [state.json()["step_id"] for state in states] == [step["id"] for step in steps]


async def test_a_cancelled_run_stops_while_its_step_waits(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    run_id = (await send_task(client, thread_id, [str(REVIEW)]))["run"]["id"]

    cancelled = await client.post(f"/runs/{run_id}/cancel")

    assert cancelled.status_code == 202, cancelled.text
    assert (await _run(client, run_id))["status"] == "cancelled"
    assert (await _steps(client, run_id))[-1][0] == REVIEW
    assert (await _steps(client, run_id))[-1][1] != "waiting"


async def test_a_run_stops_at_the_limit_of_its_steps(client: AsyncClient) -> None:
    thread_id = await open_thread(client)

    sent = await send_task(client, thread_id, run_config={"max_steps": 2})

    run = await _run(client, sent["run"]["id"])
    assert run["status"] == "failed"
    assert [node for node, _ in await _steps(client, run["id"])] == [ROUTER, PLANNER]


async def test_a_retry_walks_on_from_a_copy_of_the_state_before_its_step(
    client: AsyncClient, graphs: FakeScriptedWalkGraphs
) -> None:
    thread_id = await open_thread(client)
    first = await _walked_to_its_end(client, thread_id)
    planner_step = (await client.get(f"/runs/{first}/steps")).json()["items"][1]

    retried = await client.post(f"/runs/{first}/retry", json={"from_step_id": planner_step["id"]})

    assert retried.status_code in {200, 201, 202}, retried.text
    second = retried.json()["id"]
    assert (await _run(client, second))["status"] == "interrupted"
    assert await _steps(client, second) == [(PLANNER, "succeeded"), (REVIEW, "waiting")]
    assert [call.method for call in graphs.calls] == ["start", "resume", "continue_after_stop"]
