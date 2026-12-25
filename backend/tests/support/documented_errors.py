"""Every error that the API sends is listed for its operation in the schema of the API.

The errors of an operation are declared by hand where they are raised (`@raises`), so the schema can
miss one. The suite checks each error it sees against the schema, as Schemathesis checks that a
status is documented, but with the requests the tests already send.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from fastapi.routing import APIRoute

from khoailanggraph.api.error_statuses import HTTP_STATUSES
from khoailanggraph.shared.types.errors import ERRORS, ErrorCode

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from fastapi import FastAPI, Request

    from khoailanggraph.shared.types.errors import AppError

# An error that no operation declares: a failure of the server, not a rule of the API.
UNDECLARED_CODES = frozenset({ErrorCode.INTERNAL_ERROR})


def _full_paths(routes: Iterable[object], prefix: str = "") -> Iterator[tuple[APIRoute, str]]:
    """Each route of the app with its path in the schema, the prefixes of its routers included."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route, prefix + route.path
        elif isinstance(router := getattr(route, "original_router", None), APIRouter):
            yield from _full_paths(router.routes, prefix + router.prefix)


def _operation_of(app: FastAPI, route: APIRoute, method: str) -> dict[str, Any]:
    paths: dict[str, dict[str, dict[str, Any]]] = app.openapi()["paths"]
    for known, path in _full_paths(app.routes):
        if known is route:
            return paths[path][method.lower()]
    msg = f"{method} {route.path} is not a route of the app"
    raise LookupError(msg)


def check_documented(error: AppError, request: Request) -> None:
    """Fail when the schema of the operation that sends this error does not list it."""
    route = request.scope.get("route")
    if not isinstance(route, APIRoute) or not route.include_in_schema:
        return
    if error.code in UNDECLARED_CODES:
        return
    operation = _operation_of(request.app, route, request.method)
    spec = ERRORS[error.code]
    response = operation["responses"].get(str(HTTP_STATUSES.get(error.code)), {})
    titles = str(response.get("description", "")).split(", ")
    if spec.title not in titles:
        msg = (
            f"{request.method} {route.path} sends {error.code}, which its schema does not list: "
            f"declare it with @raises on the route or on the dependency that raises it"
        )
        raise AssertionError(msg)
