"""The guards of the version router hold for every route, including one added later.

A route is open only to a signed-in user unless it opens or closes a session, and every
state-changing route refuses a request without an `Origin`. Each route is read from the schema of
the app, so a new route is checked without a change here.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.router import v1_router
from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.modules.accounts.infrastructure.auth.router import router as auth_router
from khoailanggraph.modules.artifacts.infrastructure.api.dependencies import (
    owned_artifact,
    owned_item,
    owned_item_or_deleted,
)
from khoailanggraph.modules.documents.infrastructure.api.dependencies import owned_document
from khoailanggraph.modules.exports.infrastructure.api.dependencies import owned_export
from khoailanggraph.modules.projects.infrastructure.dependencies import owned_project
from khoailanggraph.modules.runs.infrastructure.api.dependencies import owned_run
from khoailanggraph.modules.threads.infrastructure.api.dependencies import owned_thread
from khoailanggraph.modules.trace_links.infrastructure.dependencies import (
    open_artifact,
    open_item_or_deleted,
)
from khoailanggraph.shared.types.media_types import MediaType
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.dependencies.models import Dependant
    from starlette.routing import BaseRoute

ORIGIN = {"Origin": "http://localhost:3000"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# An open route that responds 401 itself: to a wrong password.
WRONG_PASSWORD_PATHS = {f"{V1_PREFIX}/auth/login"}
ANY_ID = "00000000-0000-0000-0000-000000000000"
PROBLEM_SCHEMA = "#/components/schemas/Problem"
PATH_PARAMETER = re.compile(r"\{[^}]+\}")
PATH_PARAMETER_NAME = re.compile(r"\{(\w+)(?::[^}]*)?\}")


@pytest.fixture
async def app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = make_settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'guards.db'}")
    async with open_app(settings) as application:
        yield application


def _open_paths() -> set[str]:
    return {
        f"{V1_PREFIX}{route.path}" for route in auth_router.routes if isinstance(route, APIRoute)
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
        statuses = {
            (method, path): (
                await client.request(method, PATH_PARAMETER.sub(ANY_ID, path))
            ).status_code
            for method, path in guarded
        }

    assert {operation: status for operation, status in statuses.items() if status != 401} == {}


async def test_every_state_changing_route_refuses_a_request_without_an_origin(
    app: FastAPI,
) -> None:
    changing = [
        (method, path) for method, path in _v1_operations(app) if method not in SAFE_METHODS
    ]
    assert changing
    async with _client(app, {}) as client:
        statuses = {
            (method, path): (
                await client.request(method, PATH_PARAMETER.sub(ANY_ID, path))
            ).status_code
            for method, path in changing
        }

    assert {operation: status for operation, status in statuses.items() if status != 403} == {}


async def test_an_unknown_path_responds_by_the_session_whatever_its_origin(app: FastAPI) -> None:
    async with _client(app, {}) as client:
        response = await client.post(f"{V1_PREFIX}/no-such-path")

    assert response.status_code == 401


# Each id of the path that names a resource of a user, and the dependencies that find it for its
# owner only. An id of a part of a resource (`step_id`, `session_id`) is checked by its route.
OWNED_BY_ID: dict[str, set[Callable[..., Awaitable[object]]]] = {
    "project_id": {owned_project},
    "thread_id": {owned_thread},
    "run_id": {owned_run},
    "artifact_id": {owned_artifact, open_artifact},
    "item_id": {owned_item, owned_item_or_deleted, open_item_or_deleted},
    "document_id": {owned_document},
    "export_id": {owned_export},
}
CHECKED_BY_THE_ROUTE = {"step_id", "session_id"}


def _routes(routes: Iterable[BaseRoute]) -> Iterator[APIRoute]:
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif isinstance(original := getattr(route, "original_router", None), APIRouter):
            yield from _routes(original.routes)


def _calls(dependant: Dependant) -> set[object]:
    found: set[object] = {dependant.call}
    for dependency in dependant.dependencies:
        found |= _calls(dependency)
    return found


def test_every_id_of_a_resource_in_a_path_is_found_for_its_owner_only() -> None:
    missing = []
    for route in _routes(v1_router.routes):
        calls = _calls(route.dependant)
        for name in PATH_PARAMETER_NAME.findall(route.path):
            if not name.endswith("_id") or name in CHECKED_BY_THE_ROUTE:
                continue
            if not OWNED_BY_ID.get(name, set()) & calls:
                missing.append(f"{sorted(route.methods or ())} {route.path}: {name}")

    assert missing == []


def test_every_operation_of_the_version_router_is_grouped_under_one_tag(app: FastAPI) -> None:
    paths: dict[str, dict[str, dict[str, object]]] = app.openapi()["paths"]
    untagged = []
    for path, operations in paths.items():
        for method, operation in operations.items():
            tags = operation.get("tags")
            if path.startswith(V1_PREFIX) and not (isinstance(tags, list) and len(tags) == 1):
                untagged.append(f"{method.upper()} {path}")

    assert untagged == []


def test_every_operation_of_the_version_router_has_an_id_of_its_own(app: FastAPI) -> None:
    paths: dict[str, dict[str, dict[str, object]]] = app.openapi()["paths"]
    ids = [
        str(operation["operationId"])
        for path, operations in paths.items()
        if path.startswith(V1_PREFIX)
        for operation in operations.values()
    ]

    assert sorted(ids) == sorted(set(ids))


# The responses whose body has no fixed shape: a stream of events, a file, and documents that are
# themselves schemas of the workflow.
FREE_FORM_RESPONSES = {
    "runs_stream_run_events",
    "exports_download_export",
    "artifacts_get_content_schema",
    "workflow_get_workflow_definition",
}


def _schema_in(response: dict[str, object], media_type: str) -> object:
    content = response.get("content")
    body = content.get(media_type) if isinstance(content, dict) else None
    return body.get("schema") if isinstance(body, dict) else None


def _responses(app: FastAPI, method: str, path: str) -> dict[str, dict[str, object]]:
    paths: dict[str, dict[str, dict[str, dict[str, dict[str, object]]]]] = app.openapi()["paths"]
    return paths[path][method.lower()]["responses"]


def test_every_response_with_a_body_states_its_schema_and_every_error_is_a_problem(
    app: FastAPI,
) -> None:
    paths: dict[str, dict[str, dict[str, object]]] = app.openapi()["paths"]
    unstated, other_errors = [], []
    for method, path in _v1_operations(app):
        name = str(paths[path][method.lower()]["operationId"])
        for status, response in _responses(app, method, path).items():
            if status == "204":
                continue
            if status.startswith("2"):
                if not _schema_in(response, "application/json") and name not in FREE_FORM_RESPONSES:
                    unstated.append(f"{name} {status}")
            elif _schema_in(response, MediaType.PROBLEM_JSON) != {"$ref": PROBLEM_SCHEMA}:
                other_errors.append(f"{name} {status}")

    assert (unstated, other_errors) == ([], [])


def _errors(app: FastAPI, method: str, path: str) -> set[str]:
    return {status for status in _responses(app, method, path) if status.startswith("4")}


def test_the_errors_of_each_operation_follow_the_guards_of_its_routers(app: FastAPI) -> None:
    open_paths = _open_paths()
    wrong = []
    for method, path in _v1_operations(app):
        errors = _errors(app, method, path)
        signed_in = path not in open_paths
        changing = method not in SAFE_METHODS
        unauthenticated = signed_in or path in WRONG_PASSWORD_PATHS
        if ("401" in errors) != unauthenticated or ("403" in errors) != changing:
            wrong.append(f"{method} {path}: {sorted(errors)}")

    assert wrong == []


def test_an_operation_that_finds_a_resource_for_its_owner_lists_not_found(app: FastAPI) -> None:
    owned = set().union(*OWNED_BY_ID.values())
    missing = [
        f"{method} {route.path}"
        for route in _routes(v1_router.routes)
        if owned & _calls(route.dependant)
        for method in route.methods or ()
        if "404" not in _errors(app, method, V1_PREFIX + route.path)
    ]

    assert missing == []


def test_an_operation_lists_only_the_errors_it_can_respond_with(app: FastAPI) -> None:
    assert _errors(app, "GET", f"{V1_PREFIX}/me") == {"401", "429"}
    assert _errors(app, "GET", f"{V1_PREFIX}/projects/{{project_id}}") == {
        "401",
        "404",
        "422",
        "429",
    }
    assert _errors(app, "POST", f"{V1_PREFIX}/runs/{{run_id}}/resume") == {
        "401",
        "403",
        "404",
        "409",
        "422",
        "429",
    }
    assert _errors(app, "POST", f"{V1_PREFIX}/auth/login") == {"401", "403", "422", "429"}
