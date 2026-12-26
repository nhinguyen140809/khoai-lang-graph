"""Phase D.2 gate over httpx/ASGI: every account endpoint of docs/API.md §5.

Parity with the frontend fixtures: register answers 201 with the user, login
answers 204 and sets the cookie, everything else answers 401 with the
`unauthenticated` code until signed in, and PATCH /me/settings changes the
six server-managed fields with 422 field problems when the body misses them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
from pathlib import Path
from tempfile import gettempdir

import pytest

if TYPE_CHECKING:
    from fastapi import FastAPI

from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from support.app import open_app
from support.settings import make_settings

TEST_DB = Path(gettempdir()) / "khoailang-white-box-auth.db"


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    """An app per test on a throwaway SQLite file, tables fresh."""
    TEST_DB.unlink(missing_ok=True)
    url = f"sqlite+aiosqlite:///{TEST_DB}"
    settings = make_settings(database_url=url)
    try:
        async with open_app(settings) as application:
            yield application
    finally:
        TEST_DB.unlink(missing_ok=True)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """An httpx client without running the lifespan modules twice."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


REGISTER = {
    "email": "linh.pham@example.com",
    "password": "secret12",
    "display_name": "Linh Pham",
}
SETTINGS_BODY = {
    "theme": "dark",
    "ui_language": "en",
    "default_output_language": "vi",
    "default_run_config": {
        "review_checkpoints": None,
        "max_steps": 100,
        "max_cost_usd": None,
        "parameters": None,
    },
    "notify_on_interrupt": True,
    "notify_on_run_finished": True,
}


async def test_register_responds_201_with_the_user(client: AsyncClient) -> None:
    response = await client.post("/auth/register", json=REGISTER)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == REGISTER["email"]
    assert body["display_name"] == REGISTER["display_name"]
    assert body["role"] == "user"
    assert body["status"] == "active"
    assert "password" not in body
    assert "password_hash" not in body


async def test_register_twice_responds_422_field_problem(
    client: AsyncClient,
) -> None:
    await client.post("/auth/register", json=REGISTER)
    response = await client.post("/auth/register", json=REGISTER)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert {"field": "email", "message": "An account with this email exists."} in body["errors"]


async def test_every_protected_endpoint_without_a_session(
    client: AsyncClient,
) -> None:
    response = await client.get("/me")

    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "unauthenticated"
    assert response.headers["content-type"].startswith("application/problem+json")

    response = await client.get("/anything-unknown")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


async def test_validate_qas_problem_details_on_bad_body(client: AsyncClient) -> None:
    response = await client.post("/auth/register", json={"email": "not-an-email"})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert body["title"] == "Validation failed"


async def test_login_logout_cycle(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)

    response = await client.post(
        "/auth/login", json={"email": REGISTER["email"], "password": "secret12"}
    )
    assert response.status_code == 204
    cookie = response.cookies.get("khoailanggraph_session")
    assert cookie

    me_response = await client.get("/me")
    assert me_response.status_code == 200
    assert me_response.json()["email"] == REGISTER["email"]

    response = await client.post("/auth/logout")
    assert response.status_code == 204

    me_response = await client.get("/me")
    assert me_response.status_code == 401


async def test_login_wrong_password_401(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)
    response = await client.post(
        "/auth/login", json={"email": REGISTER["email"], "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"
    assert response.json()["detail"] == "The email or the password is wrong."


async def test_settings_get_patch(client: AsyncClient) -> None:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})

    default_settings = await client.get("/me/settings")
    assert default_settings.status_code == 200
    body = default_settings.json()
    assert body["theme"] == "system"
    assert body["preferred_view"] is None, "nothing is chosen for the user"
    assert {
        "user_id",
        "theme",
        "ui_language",
        "preferred_view",
        "default_output_language",
        "default_run_config",
        "notify_on_interrupt",
        "notify_on_run_finished",
        "created_at",
        "updated_at",
    } == set(body)

    replaced = await client.patch("/me/settings", json=SETTINGS_BODY)
    assert replaced.status_code == 200
    assert replaced.json()["default_output_language"] == "vi"
    assert replaced.json()["default_run_config"]["max_steps"] == 100

    changed = await client.patch("/me/settings", json={"preferred_view": "developer"})
    assert changed.json()["preferred_view"] == "developer"

    again = (await client.get("/me/settings")).json()
    assert again == changed.json()
    assert again["default_output_language"] == "vi", "a field left out keeps its value"
    assert again["default_run_config"]["max_steps"] == 100

    empty = await client.patch("/me/settings", json={})
    assert empty.status_code == 200
    assert empty.json() == again


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"theme": "neon"}, "theme"),
        ({"theme": None}, "theme"),
        ({"preferred_view": "expert"}, "preferred_view"),
        ({"default_run_config": None}, "default_run_config"),
        ({"default_run_config": {"max_steps": 0}}, "default_run_config.max_steps"),
        (
            {"default_run_config": {"review_checkpoints": ["nowhere"]}},
            "default_run_config.review_checkpoints.0",
        ),
        ({"user_id": "someone-else"}, "user_id"),
    ],
)
async def test_settings_patch_refuses_a_wrong_value_and_changes_nothing(
    client: AsyncClient, body: dict[str, object], field: str
) -> None:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    before = (await client.get("/me/settings")).json()

    response = await client.patch("/me/settings", json={"ui_language": "vi", **body})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert [problem["field"] for problem in response.json()["errors"]] == [field]
    assert (await client.get("/me/settings")).json() == before


async def test_register_refuses_a_password_shorter_than_the_auth_settings_ask(
    client: AsyncClient,
) -> None:
    response = await client.post("/auth/register", json={**REGISTER, "password": "short"})

    assert response.status_code == 422
    assert {"field": "password", "message": "Use at least 8 characters."} in response.json()[
        "errors"
    ]


async def test_profile_patch_trims_the_name_and_a_null_avatar_removes_it(
    client: AsyncClient,
) -> None:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    avatar = await client.patch(
        "/me", json={"display_name": "  Linh  ", "avatar_url": "https://example.com/a.png"}
    )

    removed = await client.patch("/me", json={"avatar_url": None})

    assert (avatar.json()["display_name"], avatar.json()["avatar_url"]) == (
        "Linh",
        "https://example.com/a.png",
    )
    assert (removed.json()["display_name"], removed.json()["avatar_url"]) == ("Linh", None)


async def test_profile_patch_that_changes_nothing_keeps_the_time_of_the_last_change(
    client: AsyncClient,
) -> None:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    before = (await client.get("/me")).json()

    empty = await client.patch("/me", json={})
    same = await client.patch("/me", json={"display_name": REGISTER["display_name"]})

    assert empty.json()["updated_at"] == same.json()["updated_at"] == before["updated_at"]


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"display_name": "   "}, "display_name"),
        ({"display_name": None}, "display_name"),
        ({"display_name": "x" * 101}, "display_name"),
        ({"avatar_url": "javascript:alert(1)"}, "avatar_url"),
        ({"avatar_url": "https://"}, "avatar_url"),
    ],
)
async def test_profile_patch_refuses_a_wrong_value_and_changes_nothing(
    client: AsyncClient, body: dict[str, object], field: str
) -> None:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    before = (await client.get("/me")).json()

    response = await client.patch("/me", json=body)

    assert response.status_code == 422
    assert [problem["field"] for problem in response.json()["errors"]] == [field]
    assert (await client.get("/me")).json() == before
