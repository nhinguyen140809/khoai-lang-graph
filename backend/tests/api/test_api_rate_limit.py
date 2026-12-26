"""Which requests the API counts together, and what it answers over a limit."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import ValidationError
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.shared.settings import RateLimitSettings, RateLimitStoreKind
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from fastapi import FastAPI

ORIGIN = {"Origin": "http://testserver"}
EMAIL = "ada@example.com"
PASSWORD = "long enough"  # noqa: S105 - of a test account
PERIOD = timedelta(hours=1)
LOGIN_ATTEMPTS = 3


@pytest.fixture(params=list(RateLimitStoreKind))
async def app(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = make_settings(database_url=f"sqlite:///{tmp_path / 'api.db'}")
    limits = settings.rate_limits.model_copy(
        update={
            "rate_limit_store": request.param,
            "rate_limit_period": PERIOD,
            "rate_limit_max_requests": 8,
            "rate_limit_max_run_requests": 2,
            "rate_limit_max_auth_attempts": 6,
            "rate_limit_max_login_attempts": LOGIN_ATTEMPTS,
        }
    )
    async with open_app(settings.model_copy(update={"rate_limits": limits})) as application:
        yield application


def _client(app: FastAPI, address: str = "203.0.113.1") -> AsyncClient:
    transport = ASGITransport(app=app, client=(address, 1234))
    return AsyncClient(
        transport=transport, base_url=f"http://testserver{V1_PREFIX}", headers=ORIGIN
    )


async def _login(client: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return await client.post("/auth/login", json={"email": email, "password": password})


async def _signed_in(app: FastAPI) -> AsyncClient:
    client = _client(app)
    body = {"email": EMAIL, "password": PASSWORD, "display_name": "Ada"}
    assert (await client.post("/auth/register", json=body)).status_code == 201
    assert (await _login(client)).status_code == 204
    return client


def _assert_limited(response: Response) -> None:
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) >= 1


async def test_guesses_for_one_account_are_counted_over_all_addresses(app: FastAPI) -> None:
    answers = [
        await _login(_client(app, f"203.0.113.{number}"), email, "a guess")
        for number, email in enumerate([EMAIL, EMAIL.upper(), EMAIL, EMAIL])
    ]

    assert [answer.status_code for answer in answers[:3]] == [401, 401, 401]
    _assert_limited(answers[3])
    other = await _login(_client(app, "203.0.113.9"), "bob@example.com", "a guess")
    assert other.status_code == 401


async def test_the_wait_follows_from_the_period_of_the_settings(app: FastAPI) -> None:
    for _ in range(LOGIN_ATTEMPTS):
        await _login(_client(app), password="a guess")

    limited = await _login(_client(app), password="a guess")

    one_attempt = PERIOD.total_seconds() / LOGIN_ATTEMPTS
    assert int(limited.headers["Retry-After"]) == pytest.approx(one_attempt, abs=30)


async def test_attempts_of_one_address_are_counted_over_all_accounts(app: FastAPI) -> None:
    client = _client(app)

    answers = [await _login(client, f"user{number}@example.com") for number in range(7)]

    assert {answer.status_code for answer in answers[:6]} == {401}
    _assert_limited(answers[6])


async def test_attempts_with_a_body_that_is_refused_are_counted_too(app: FastAPI) -> None:
    client = _client(app)

    answers = [await client.post("/auth/login", json={}) for _ in range(7)]

    assert {answer.status_code for answer in answers[:6]} == {422}
    _assert_limited(answers[6])


async def test_people_behind_a_trusted_proxy_are_told_apart(app: FastAPI) -> None:
    proxied = ProxyHeadersMiddleware(app, trusted_hosts="10.0.0.1")  # type: ignore[arg-type]
    transport = ASGITransport(app=proxied, client=("10.0.0.1", 1))  # type: ignore[arg-type]
    async with AsyncClient(
        transport=transport, base_url=f"http://testserver{V1_PREFIX}", headers=ORIGIN
    ) as http:

        async def attempt(number: int, address: str) -> Response:
            return await http.post(
                "/auth/login",
                json={"email": f"user{number}@example.com", "password": "a guess"},
                headers={"X-Forwarded-For": address},
            )

        first = [await attempt(number, "203.0.113.1") for number in range(7)]
        second = await attempt(8, "203.0.113.2")

    _assert_limited(first[6])
    assert second.status_code == 401


async def test_the_requests_that_make_a_model_work_have_a_lower_limit(app: FastAPI) -> None:
    client = await _signed_in(app)
    missing = "00000000-0000-4000-8000-000000000000"
    paths = [f"/threads/{missing}/messages", f"/runs/{missing}/resume", f"/runs/{missing}/retry"]

    answers = [await client.post(path, json={}) for path in paths]

    assert [answer.status_code for answer in answers[:2]] == [404, 404]
    _assert_limited(answers[2])
    assert (await client.get("/projects")).status_code == 200


async def test_all_requests_of_a_user_are_counted(app: FastAPI) -> None:
    client = await _signed_in(app)

    answers = [await client.get("/projects") for _ in range(9)]

    assert {answer.status_code for answer in answers[:8]} == {200}
    _assert_limited(answers[8])


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_limit_of_no_request_is_refused(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_MAX_RUN_REQUESTS", value)

    with pytest.raises(ValidationError):
        RateLimitSettings()
