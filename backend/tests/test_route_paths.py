"""The path of a route is found from its endpoint, so every route of the app needs a name of its
own."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from fastapi import APIRouter, FastAPI, Request
from starlette.routing import NoMatchFound, Route

from khoailanggraph.main import create_app
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.shared.types.aggregate_ids import ItemId  # noqa: TC001 - FastAPI reads the annotation at run time
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from starlette.routing import BaseRoute

PREFIX = "/root/v9"
ITEM_ID = UUID("00000000-0000-0000-0000-000000000001")


async def get_item(item_id: ItemId) -> None:
    """A route of the app under test."""


async def not_a_route() -> None:
    """A function that no route serves."""


def _request() -> Request:
    router = APIRouter(prefix=PREFIX)
    router.add_api_route("/items/{item_id}", get_item)
    app = FastAPI()
    app.include_router(router)
    return Request({"type": "http", "app": app})


def test_the_path_holds_the_prefix_of_the_router_and_the_parameters() -> None:
    assert path_to(_request(), get_item, item_id=ITEM_ID) == f"{PREFIX}/items/{ITEM_ID}"


def test_a_function_that_serves_no_route_has_no_path() -> None:
    with pytest.raises(NoMatchFound):
        path_to(_request(), not_a_route)


def _routes(routes: Iterable[BaseRoute]) -> Iterator[Route]:
    """Every route of the app, also those of the routers it includes."""
    for route in routes:
        if isinstance(route, Route):
            yield route
        elif isinstance(router := getattr(route, "original_router", None), APIRouter):
            yield from _routes(router.routes)


def test_every_route_of_the_app_has_a_name_of_its_own() -> None:
    app = create_app(make_settings(database_url="sqlite+aiosqlite:///:memory:"))

    names = Counter(route.name for route in _routes(app.routes))

    assert {name: count for name, count in names.items() if count > 1} == {}
