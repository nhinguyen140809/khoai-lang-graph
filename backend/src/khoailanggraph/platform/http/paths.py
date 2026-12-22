"""The paths of the routes of an app, found from their endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from fastapi import Request


class Endpoint(Protocol):
    """The function of a route, which names the route."""

    __name__: str


def path_to(request: Request, endpoint: Endpoint, **params: object) -> str:
    """The path of the route that the endpoint serves, with the prefix of its router and these
    path parameters."""
    values = {name: str(value) for name, value in params.items()}
    return str(request.app.url_path_for(endpoint.__name__, **values))
