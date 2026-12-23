"""A signed-in client of an app with its own database, and the steps of a run over the API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from httpx import ASGITransport, AsyncClient, Response

from khoailanggraph.api.versions import V1_PREFIX
from support.api_helpers import REGISTER, TASK
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from fastapi import FastAPI

DATABASE_FILE = "app.db"


@pytest.fixture
async def app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    """The app over a database of its own, which the test leaves behind in its temp folder."""
    settings = make_settings(database_url=f"sqlite+aiosqlite:///{tmp_path / DATABASE_FILE}")
    async with open_app(settings) as application:
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """A client of `app` that sends the origin of the web app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


async def open_thread(client: AsyncClient) -> str:
    """Register, sign in and open a thread in a new project; returns the id of the thread."""
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    project = await client.post("/projects", json={"name": "Mentors"})
    thread = await client.post(f"/projects/{project.json()['id']}/threads")
    return str(thread.json()["id"])


async def send_task(
    client: AsyncClient, thread_id: str, reviews: list[str] | None = None, **extra: Any
) -> dict[str, Any]:
    """Send the demo task to the thread, pausing at `reviews`; returns the created message."""
    body: dict[str, Any] = {"content": TASK, **extra}
    if reviews is not None:
        body["run_config"] = {"review_checkpoints": reviews}
    response = await client.post(f"/threads/{thread_id}/messages", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def pending_interrupt(client: AsyncClient, run_id: str) -> dict[str, Any]:
    """The one review that the run waits on."""
    response = await client.get(f"/runs/{run_id}/interrupts", params={"status": "pending"})
    items = response.json()["items"]
    assert len(items) == 1, items
    return dict(items[0])


async def resume_run(
    client: AsyncClient, run_id: str, interrupt: dict[str, Any], **body: Any
) -> Response:
    """Answer the review of the run with `body`."""
    return await client.post(
        f"/runs/{run_id}/resume", json={"interrupt_id": interrupt["id"], **body}
    )
