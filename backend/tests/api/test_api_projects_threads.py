"""Phase D.3 gate over httpx/ASGI: projects and threads of docs/API.md §5."""

from __future__ import annotations

from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.runs.infrastructure.read_models.project_activity import ROLLUP_ORDER
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.threads.infrastructure import repositories as thread_repositories
from khoailanggraph.modules.threads.infrastructure.messages.message_store import lock_thread
from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.http.responses.pages import encode_cursor
from khoailanggraph.shared.kernel.aggregate_ids import ThreadId
from khoailanggraph.shared.kernel.run_status import RunStatus
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from sqlalchemy import Select

TEST_DB = Path(gettempdir()) / "khoailang-white-box-projects.db"

REGISTER = {
    "email": "d3@example.com",
    "password": "secret12",
    "display_name": "Project Owner",
}
PROJECT_BODY = {"name": "Mentor platform", "description": "Find mentors", "output_language": "en"}


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    """An app per test on a throwaway SQLite file, tables already present."""
    TEST_DB.unlink(missing_ok=True)
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{TEST_DB}",
    )
    try:
        async with open_app(settings) as application:
            yield application
    finally:
        TEST_DB.unlink(missing_ok=True)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


@pytest.fixture
async def signed_in(client: AsyncClient) -> AsyncClient:
    """A client that registered and signed in once."""
    await client.post("/auth/register", json=REGISTER)
    response = await client.post(
        "/auth/login", json={"email": REGISTER["email"], "password": "secret12"}
    )
    assert response.status_code == 204
    return client


async def test_projects_empty_then_create(signed_in: AsyncClient) -> None:
    listing = await signed_in.get("/projects")
    body = listing.json()
    assert listing.status_code == 200
    assert body["items"] == []
    assert body["next_cursor"] is None
    assert set(body) == {"items", "next_cursor"}


async def test_create_project_returns_201_location_full_shape(
    signed_in: AsyncClient,
) -> None:
    response = await signed_in.post("/projects", json=PROJECT_BODY)

    assert response.status_code == 201
    location = response.headers["location"]
    assert location == f"{V1_PREFIX}/projects/{response.json()['id']}"
    body = response.json()
    assert set(body) == {
        "id",
        "owner_id",
        "name",
        "description",
        "status",
        "output_language",
        "run_config",
        "initial_message_id",
        "model_overrides",
        "item_counts",
        "unfinished_run_counts",
        "rollup_run_status",
        "last_activity_at",
        "created_at",
        "updated_at",
    }
    assert body["name"] == "Mentor platform"
    assert body["status"] == "active"
    assert body["run_config"] == {
        "review_checkpoints": None,
        "max_steps": None,
        "max_cost_usd": None,
        "parameters": None,
    }
    assert body["model_overrides"] == {}
    assert body["item_counts"] == {}
    assert body["unfinished_run_counts"] == {"queued": 0, "running": 0, "interrupted": 0}
    assert body["rollup_run_status"] is None
    assert body["last_activity_at"] is not None
    assert body["initial_message_id"] is None
    assert body["created_at"] is not None
    assert body["updated_at"] is not None


async def test_create_project_blank_name_422(signed_in: AsyncClient) -> None:
    response = await signed_in.post("/projects", json={"name": "   ", "output_language": "en"})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert {"field": "name", "message": "Enter a name."} in body["errors"]


async def test_get_project_404(signed_in: AsyncClient) -> None:
    missing = uuid4()
    response = await signed_in.get(f"/projects/{missing}")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert response.json()["detail"] == "The project does not exist."


async def test_thread_lifecycle_matches_frontend_contract(
    signed_in: AsyncClient,
) -> None:
    created = await signed_in.post("/projects", json=PROJECT_BODY)
    project_id = created.json()["id"]

    threads = await signed_in.get(f"/projects/{project_id}/threads")
    assert threads.status_code == 200
    assert threads.json()["items"] == []

    response = await signed_in.post(f"/projects/{project_id}/threads")
    assert response.status_code == 201
    assert response.headers["location"] == f"{V1_PREFIX}/threads/{response.json()['id']}"
    thread = response.json()
    assert set(thread) == {
        "id",
        "project_id",
        "created_by",
        "title",
        "status",
        "current_stage",
        "active_run_id",
        "latest_run_status",
        "last_message_at",
        "created_at",
        "updated_at",
    }
    assert thread["title"] is None
    assert thread["current_stage"] is None
    assert thread["active_run_id"] is None
    assert thread["latest_run_status"] is None

    listing = await signed_in.get(f"/projects/{project_id}/threads")
    assert listing.json()["items"][0]["id"] == thread["id"]

    one = await signed_in.get(f"/threads/{thread['id']}")
    assert one.status_code == 200
    assert one.json()["id"] == thread["id"]


async def test_threads_of_missing_project_404(signed_in: AsyncClient) -> None:
    missing = uuid4()
    list_response = await signed_in.get(f"/projects/{missing}/threads")
    create_response = await signed_in.post(f"/projects/{missing}/threads")

    assert list_response.status_code == 404
    assert create_response.status_code == 404
    assert list_response.json()["detail"] == "The project does not exist."


async def test_projects_archived_filter(signed_in: AsyncClient) -> None:
    await signed_in.post("/projects", json=PROJECT_BODY)
    missing = await signed_in.get("/projects?status=archived")

    assert missing.status_code == 200
    assert missing.json()["items"] == []


async def test_a_project_may_be_created_without_a_name(signed_in: AsyncClient) -> None:
    response = await signed_in.post("/projects", json={"description": "An idea"})

    assert response.status_code == 201
    assert response.json()["name"] is None
    assert response.json()["output_language"] == "en"


async def test_a_language_left_out_is_the_default_language_of_the_user(
    signed_in: AsyncClient,
) -> None:
    saved = await signed_in.patch("/me/settings", json={"default_output_language": "vi"})
    assert saved.status_code == 200

    response = await signed_in.post("/projects", json={"name": "Dự án"})

    assert response.json()["output_language"] == "vi"


async def test_a_problem_of_a_project_change_names_the_field_of_the_request(
    signed_in: AsyncClient,
) -> None:
    project_id = (await signed_in.post("/projects", json=PROJECT_BODY)).json()["id"]

    response = await signed_in.patch(
        f"/projects/{project_id}", json={"run_config": {"max_steps": 0}, "status": None}
    )

    assert response.status_code == 422
    fields = {problem["field"] for problem in response.json()["errors"]}
    assert fields == {"run_config.max_steps", "status"}


async def test_a_name_of_spaces_is_refused(signed_in: AsyncClient) -> None:
    response = await signed_in.post("/projects", json={"name": "   "})

    assert response.status_code == 422


async def test_the_project_list_is_filtered_by_the_status_of_the_latest_runs(
    signed_in: AsyncClient,
) -> None:
    started = (await signed_in.post("/projects", json=PROJECT_BODY)).json()["id"]
    unstarted = (await signed_in.post("/projects", json={"name": "Idea"})).json()["id"]
    thread = (await signed_in.post(f"/projects/{started}/threads")).json()["id"]
    await signed_in.post(f"/threads/{thread}/messages", json={"content": "Build it"})

    async def ids(**params: object) -> set[str]:
        response = await signed_in.get("/projects", params=params)  # type: ignore[arg-type]
        assert response.status_code == 200
        return {entry["id"] for entry in response.json()["items"]}

    assert await ids(rollup_run_status="none") == {unstarted}
    assert await ids(rollup_run_status="succeeded") == {started}
    assert await ids(rollup_run_status=["none", "succeeded"]) == {started, unstarted}
    assert await ids(rollup_run_status="interrupted") == set()
    assert await ids(last_activity_after="2999-01-01T00:00:00Z") == set()
    assert await ids(last_activity_after="2000-01-01T00:00:00Z") == {started, unstarted}
    invalid = await signed_in.get("/projects", params={"rollup_run_status": "done"})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "invalid_request"
    thread_view = (await signed_in.get(f"/threads/{thread}")).json()
    assert thread_view["latest_run_status"] == "succeeded"
    assert thread_view["active_run_id"] is None


async def _create(signed_in: AsyncClient, **body: object) -> str:
    response = await signed_in.post("/projects", json={"name": "P", **body})
    return str(response.json()["id"])


async def _add_run(app: FastAPI, project_id: str, thread_id: str, status: str) -> None:
    """A run of a thread in a status, written straight into the database."""
    async with container_of(app).session_factory()() as session:
        thread = await session.get(ThreadRow, UUID(thread_id))
        assert thread is not None
        session.add(
            RunRow(
                thread_id=UUID(thread_id),
                project_id=UUID(project_id),
                number=1,
                started_by=thread.created_by,
                workflow_name="requirements_engineering",
                workflow_version=2,
                status=status,
                current_stage="planning",
                run_config_json=b"{}",
            )
        )
        await session.commit()


async def test_a_project_can_be_renamed_and_archived(signed_in: AsyncClient) -> None:
    project_id = await _create(signed_in)

    response = await signed_in.patch(
        f"/projects/{project_id}",
        json={"name": "  Mentors  ", "description": "Find mentors", "status": "archived"},
    )

    body = response.json()
    assert response.status_code == 200
    assert (body["name"], body["description"], body["status"]) == (
        "Mentors",
        "Find mentors",
        "archived",
    )
    assert set(body) >= {"item_counts", "unfinished_run_counts", "rollup_run_status"}
    active = (await signed_in.get("/projects")).json()["items"]
    assert active == []
    archived = (await signed_in.get("/projects", params={"status": "archived"})).json()["items"]
    assert [entry["id"] for entry in archived] == [project_id]


async def test_a_field_left_out_of_a_patch_keeps_its_value(signed_in: AsyncClient) -> None:
    project_id = await _create(signed_in, description="Keep me")

    response = await signed_in.patch(f"/projects/{project_id}", json={"status": "archived"})

    assert response.json()["description"] == "Keep me"
    assert response.json()["name"] == "P"
    cleared = await signed_in.patch(f"/projects/{project_id}", json={"description": None})
    assert cleared.json()["description"] is None


async def test_the_run_settings_and_the_models_of_a_project_are_checked(
    signed_in: AsyncClient,
) -> None:
    project_id = await _create(signed_in)

    ok = await signed_in.patch(
        f"/projects/{project_id}",
        json={
            "run_config": {
                "review_checkpoints": ["checkpoint_analysis"],
                "max_steps": 40,
                "max_cost_usd": 1.5,
                "parameters": {"max_turns": 8},
            },
            "model_overrides": {"analyst": "openai:deepseek-v4.1-flash"},
        },
    )
    assert ok.status_code == 200
    assert ok.json()["run_config"]["parameters"] == {"max_turns": 8}
    assert ok.json()["model_overrides"] == {"analyst": "openai:deepseek-v4.1-flash"}

    bad = await signed_in.patch(
        f"/projects/{project_id}",
        json={
            "name": "   ",
            "run_config": {
                "review_checkpoints": ["checkpoint_analysis", "checkpoint_analysis", "nowhere"],
                "max_steps": 0,
                "max_cost_usd": -1,
                "parameters": {"max_turns": 500, "speed": 1},
            },
            "model_overrides": {"cook": "openai:gpt-4.1", "analyst": "nobody:nothing"},
        },
    )

    assert bad.status_code == 422
    assert bad.json()["code"] == "validation_failed"
    fields = {error["field"] for error in bad.json()["errors"]}
    assert fields == {
        "name",
        "run_config.review_checkpoints.1",
        "run_config.review_checkpoints.2",
        "run_config.max_steps",
        "run_config.max_cost_usd",
        "run_config.parameters.max_turns",
        "run_config.parameters.speed",
        "model_overrides.cook",
        "model_overrides.analyst",
    }
    unchanged = (await signed_in.get(f"/projects/{project_id}")).json()
    assert unchanged["name"] == "P"
    assert unchanged["run_config"]["max_steps"] == 40


async def test_a_patch_with_a_field_that_does_not_exist_is_refused(signed_in: AsyncClient) -> None:
    project_id = await _create(signed_in)

    response = await signed_in.patch(f"/projects/{project_id}", json={"owner_id": "x"})

    assert response.status_code == 422


async def test_a_deleted_project_and_everything_under_it_is_gone(signed_in: AsyncClient) -> None:
    project_id = await _create(signed_in)
    thread_id = (await signed_in.post(f"/projects/{project_id}/threads")).json()["id"]

    response = await signed_in.delete(f"/projects/{project_id}")

    assert response.status_code == 204
    assert (await signed_in.get(f"/projects/{project_id}")).status_code == 404
    assert (await signed_in.get(f"/threads/{thread_id}")).status_code == 404
    assert (await signed_in.get(f"/projects/{project_id}/threads")).status_code == 404
    assert (await signed_in.get("/projects")).json()["items"] == []
    assert (await signed_in.get("/threads")).json()["items"] == []
    assert (await signed_in.delete(f"/projects/{project_id}")).status_code == 404


@pytest.mark.parametrize("status", ["queued", "running", "interrupted"])
async def test_a_project_with_an_unfinished_run_is_not_deleted(
    app: FastAPI, signed_in: AsyncClient, status: str
) -> None:
    project_id = await _create(signed_in)
    thread_id = (await signed_in.post(f"/projects/{project_id}/threads")).json()["id"]
    await _add_run(app, project_id, thread_id, status)

    response = await signed_in.delete(f"/projects/{project_id}")

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_state"
    assert (await signed_in.get(f"/projects/{project_id}")).status_code == 200


async def test_a_project_whose_run_ended_can_be_deleted(
    app: FastAPI, signed_in: AsyncClient
) -> None:
    project_id = await _create(signed_in)
    thread_id = (await signed_in.post(f"/projects/{project_id}/threads")).json()["id"]
    await _add_run(app, project_id, thread_id, "failed")

    assert (await signed_in.delete(f"/projects/{project_id}")).status_code == 204


async def test_the_threads_of_the_user_come_across_projects(signed_in: AsyncClient) -> None:
    first = await _create(signed_in)
    second = await _create(signed_in)
    older = (await signed_in.post(f"/projects/{first}/threads")).json()["id"]
    newer = (await signed_in.post(f"/projects/{second}/threads")).json()["id"]

    everything = (await signed_in.get("/threads")).json()
    one = (await signed_in.get("/threads", params={"project_id": first})).json()

    assert [entry["id"] for entry in everything["items"]] == [newer, older]
    assert [entry["id"] for entry in one["items"]] == [older]
    paged = (await signed_in.get("/threads", params={"limit": 1})).json()
    assert [entry["id"] for entry in paged["items"]] == [newer]
    assert paged["next_cursor"] == encode_cursor(1)
    rest = (
        await signed_in.get("/threads", params={"limit": 1, "cursor": paged["next_cursor"]})
    ).json()
    assert [entry["id"] for entry in rest["items"]] == [older]
    assert rest["next_cursor"] is None


async def test_a_cursor_that_no_list_returned_is_refused(signed_in: AsyncClient) -> None:
    for cursor in ("2", "not-a-cursor", encode_cursor(-1)):
        response = await signed_in.get("/threads", params={"cursor": cursor})

        assert response.status_code == 422
        assert response.json()["code"] == "validation_failed"


async def test_a_thread_can_be_retitled_archived_and_deleted(signed_in: AsyncClient) -> None:
    project_id = await _create(signed_in)
    thread_id = (await signed_in.post(f"/projects/{project_id}/threads")).json()["id"]

    changed = await signed_in.patch(
        f"/threads/{thread_id}", json={"title": " Booking ", "status": "archived"}
    )
    cleared = await signed_in.patch(f"/threads/{thread_id}", json={"title": None})
    blank = await signed_in.patch(f"/threads/{thread_id}", json={"title": "  "})
    wrong = await signed_in.patch(f"/threads/{thread_id}", json={"status": "gone"})
    renamed = await signed_in.patch(f"/threads/{thread_id}", json={"title": "Payment"})
    removed = await signed_in.delete(f"/threads/{thread_id}")

    assert (changed.json()["title"], changed.json()["status"]) == ("Booking", "archived")
    assert cleared.status_code == 422
    assert cleared.json()["errors"][0]["field"] == "title"
    assert blank.status_code == 422
    assert wrong.status_code == 422
    assert (renamed.json()["title"], renamed.json()["status"]) == ("Payment", "archived")
    assert removed.status_code == 204
    assert (await signed_in.get(f"/threads/{thread_id}")).status_code == 404
    assert (await signed_in.get(f"/projects/{project_id}/threads")).json()["items"] == []


async def test_a_thread_with_an_unfinished_run_is_not_deleted(
    app: FastAPI, signed_in: AsyncClient
) -> None:
    project_id = await _create(signed_in)
    thread_id = (await signed_in.post(f"/projects/{project_id}/threads")).json()["id"]
    await _add_run(app, project_id, thread_id, "interrupted")

    response = await signed_in.delete(f"/threads/{thread_id}")

    assert response.status_code == 409


async def test_a_run_that_starts_while_its_thread_is_deleted_keeps_the_thread(
    file_app: FastAPI, file_client: AsyncClient
) -> None:
    """A message starts a run of the thread just before the delete gets the lock of the thread."""
    await file_client.post("/auth/register", json=REGISTER)
    await file_client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    project_id = await _create(file_client)
    thread_id = (await file_client.post(f"/projects/{project_id}/threads")).json()["id"]

    def run_started_first(locked_thread_id: UUID) -> Select[UUID]:
        with make_sync_session_factory(container_of(file_app).sync_engine()).begin() as session:
            thread = session.get_one(ThreadRow, locked_thread_id)
            session.add(
                RunRow(
                    thread_id=thread.id,
                    project_id=thread.project_id,
                    number=1,
                    started_by=thread.created_by,
                    workflow_name="requirements_engineering",
                    workflow_version=2,
                    status=RunStatus.QUEUED,
                    current_stage="planning",
                    run_config_json=b"{}",
                )
            )
        return lock_thread(ThreadId(locked_thread_id))

    with patch.object(thread_repositories, "lock_thread", run_started_first):
        response = await file_client.delete(f"/threads/{thread_id}")

    assert response.status_code == 409
    assert (await file_client.get(f"/threads/{thread_id}")).status_code == 200


def test_the_rollup_of_a_project_orders_every_status_of_a_run() -> None:
    assert sorted(ROLLUP_ORDER) == sorted(RunStatus)
