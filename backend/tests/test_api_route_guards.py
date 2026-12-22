"""The guards of the version router hold for every route, including one added later.

A route is open only to a signed-in user unless it opens or closes a session, and every
state-changing route refuses a request without an `Origin`. Each route is read from the schema of
the app, so a new route is checked without a change here.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.features import me
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from fastapi import FastAPI

ORIGIN = {"Origin": "http://localhost:3000"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
ANY_ID = "00000000-0000-0000-0000-000000000000"
PATH_PARAMETER = re.compile(r"\{[^}]+\}")


@pytest.fixture
async def app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = make_settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'guards.db'}")
    async with open_app(settings) as application:
        yield application


def _open_paths() -> set[str]:
    return {
        f"{V1_PREFIX}{route.path}" for route in me.auth_router.routes if isinstance(route, APIRoute)
    }


def _v1_operations(app: FastAPI) -> list[tuple[str, str]]:
    paths: dict[str, dict[str, object]] = app.openapi()["paths"]
    return [
        (method.upper(), path)
        for path, operations in paths.items()
        if path.startswith(V1_PREFIX)
        for method in operations
    ]


def _client(app: FastAPI, headers: dict[str, str]) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver", headers=headers
    )


async def test_every_route_but_the_session_routes_needs_a_signed_in_user(app: FastAPI) -> None:
    open_paths = _open_paths()
    guarded = [(method, path) for method, path in _v1_operations(app) if path not in open_paths]
    assert guarded
    async with _client(app, ORIGIN) as client:
        answers = {
            (method, path): (
                await client.request(method, PATH_PARAMETER.sub(ANY_ID, path))
            ).status_code
            for method, path in guarded
        }

    assert {operation: status for operation, status in answers.items() if status != 401} == {}


async def test_every_state_changing_route_refuses_a_request_without_an_origin(
    app: FastAPI,
) -> None:
    changing = [
        (method, path) for method, path in _v1_operations(app) if method not in SAFE_METHODS
    ]
    assert changing
    async with _client(app, {}) as client:
        answers = {
            (method, path): (
                await client.request(method, PATH_PARAMETER.sub(ANY_ID, path))
            ).status_code
            for method, path in changing
        }

    assert {operation: status for operation, status in answers.items() if status != 403} == {}


async def test_an_unknown_path_answers_by_the_session_whatever_its_origin(app: FastAPI) -> None:
    async with _client(app, {}) as client:
        answer = await client.post(f"{V1_PREFIX}/no-such-path")

    assert answer.status_code == 401
