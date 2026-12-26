"""The account routes: password, sessions, model settings and usage."""

from __future__ import annotations

from httpx import AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.settings import get_settings
from support.api_helpers import REGISTER, TASK


async def _signed_in(file_client: AsyncClient) -> None:
    await file_client.post("/auth/register", json=REGISTER)
    await file_client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})


async def test_the_password_changes_and_other_sessions_are_revoked(
    file_client: AsyncClient,
) -> None:
    await _signed_in(file_client)
    await file_client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    assert len((await file_client.get("/me/sessions")).json()["items"]) == 2

    wrong = await file_client.post(
        "/me/password", json={"current_password": "no", "new_password": "longenough1"}
    )
    short = await file_client.post(
        "/me/password", json={"current_password": "secret12", "new_password": "short"}
    )
    same = await file_client.post(
        "/me/password",
        json={"current_password": "secret12", "new_password": "secret12"},
    )
    assert [r.json()["errors"][0]["field"] for r in (wrong, short, same)] == [
        "current_password",
        "new_password",
        "new_password",
    ]

    done = await file_client.post(
        "/me/password", json={"current_password": "secret12", "new_password": "longenough1"}
    )

    assert done.status_code == 204
    sessions = (await file_client.get("/me/sessions")).json()["items"]
    assert len(sessions) == 1
    assert sessions[0]["current"] is True


async def test_a_session_is_revoked_and_a_second_try_is_404(file_client: AsyncClient) -> None:
    await _signed_in(file_client)
    other = AsyncClient(transport=file_client._transport, base_url=f"http://testserver{V1_PREFIX}")  # noqa: SLF001 - older than the rule
    other.headers["Origin"] = "http://localhost:3000"
    await other.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    sessions = (await file_client.get("/me/sessions")).json()["items"]
    assert len(sessions) == 2
    other_id = next(s["id"] for s in sessions if not s["current"])

    assert (await file_client.delete(f"/me/sessions/{other_id}")).status_code == 204
    assert (await file_client.delete(f"/me/sessions/{other_id}")).status_code == 404
    assert (await other.get("/me")).status_code == 401
    await other.aclose()


async def test_a_session_is_listed_with_the_browser_and_the_address_that_opened_it(
    file_client: AsyncClient,
) -> None:
    await file_client.post("/auth/register", json=REGISTER)
    await file_client.post(
        "/auth/login",
        json={"email": REGISTER["email"], "password": "secret12"},
        headers={"User-Agent": "Firefox/140"},
    )

    (listed,) = (await file_client.get("/me/sessions")).json()["items"]

    assert listed["user_agent"] == "Firefox/140"
    assert listed["ip_address"] == "127.0.0.1"


async def test_model_settings_are_replaced_and_checked(file_client: AsyncClient) -> None:
    await _signed_in(file_client)
    assert (await file_client.get("/me/model-settings")).json() == {
        "items": [],
        "next_cursor": None,
    }

    bad = await file_client.put(
        "/me/model-settings",
        json={
            "items": [
                {"agent_role": "nobody", "model_id": "openai:deepseek-v4.1-flash"},
                {"agent_role": "analyst", "model_id": "openai:unknown"},
                {
                    "agent_role": "planner",
                    "model_id": "openai:deepseek-v4.1-flash",
                    "temperature": 3,
                },
            ]
        },
    )
    assert bad.status_code == 422
    assert [e["field"] for e in bad.json()["errors"]] == [
        "items.0.agent_role",
        "items.1.model_id",
        "items.2.temperature",
    ]

    good = await file_client.put(
        "/me/model-settings",
        json={"items": [{"agent_role": "analyst", "model_id": "openai:deepseek-v4.1-flash"}]},
    )
    assert good.status_code == 200
    assert good.json()["items"] == [
        {"agent_role": "analyst", "model_id": "openai:deepseek-v4.1-flash", "temperature": None}
    ]


async def test_usage_adds_up_the_steps_of_the_month(file_client: AsyncClient) -> None:
    await _signed_in(file_client)
    project = await file_client.post("/projects", json={"name": "Mentors"})
    thread = await file_client.post(f"/projects/{project.json()['id']}/threads")
    await file_client.post(f"/threads/{thread.json()['id']}/messages", json={"content": TASK})

    plain = (await file_client.get("/me/usage")).json()
    by_role = (await file_client.get("/me/usage", params={"group_by": "agent_role"})).json()

    assert plain["groups"] == []
    assert plain["budget_usd"] == 20.0
    assert plain["total"]["output_tokens"] > 0
    assert by_role["groups"]
    assert (
        sum(g["usage"]["output_tokens"] for g in by_role["groups"])
        == (plain["total"]["output_tokens"])
    )
    assert (await file_client.get("/me/usage", params={"month": "2020-01"})).json()["total"][
        "output_tokens"
    ] == 0
    assert (await file_client.get("/me/usage", params={"month": "bad"})).status_code == 400
    assert (await file_client.get("/me/usage", params={"group_by": "x"})).status_code == 400


async def test_a_user_sets_and_removes_the_budget_of_a_month(file_client: AsyncClient) -> None:
    await _signed_in(file_client)

    set_budget = await file_client.put("/me/budget", json={"budget_usd": 12.5})
    usage = await file_client.get("/me/usage")
    negative = await file_client.put("/me/budget", json={"budget_usd": -1})
    removed = await file_client.put("/me/budget", json={"budget_usd": None})

    assert set_budget.json() == {"budget_usd": 12.5}
    assert usage.json()["budget_usd"] == 12.5
    assert negative.status_code == 422
    # Removing the budget brings back the default of the server.
    assert removed.json() == {"budget_usd": get_settings().usage.default_monthly_budget_usd}
    assert "monthly_budget_usd" not in (await file_client.get("/me")).json()
