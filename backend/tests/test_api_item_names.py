"""A client can name every item it receives by its kind and its title, and never has to show a
key alone."""

from __future__ import annotations

from typing import Any

import pytest

from khoailanggraph.main import create_app
from khoailanggraph.settings import Settings

# A schema whose content holds the title of the item, through the title field of its kind.
TITLE_SOURCES = ("title", "content")
# Lists of keys that name no item: the chosen choices of a question, which the question lists
# with their labels.
NOT_ITEM_KEYS = {"QuestionAnswer.choice_keys"}


def _schemas() -> dict[str, Any]:
    app = create_app(Settings(app_env="test", database_url="sqlite+aiosqlite:///:memory:"))
    return dict(app.openapi()["components"]["schemas"])


@pytest.mark.xfail(strict=True, reason="an item reference carries no title")
def test_every_item_a_response_names_carries_its_kind_and_title() -> None:
    nameless = [
        name
        for name, schema in sorted(_schemas().items())
        if {"key", "kind"} <= set(schema.get("properties", {}))
        and not set(TITLE_SOURCES) & set(schema["properties"])
    ]

    assert nameless == []


def test_no_response_gives_a_list_of_keys() -> None:
    lists_of_keys = [
        f"{name}.{field}"
        for name, schema in sorted(_schemas().items())
        for field, value in schema.get("properties", {}).items()
        if field.endswith("keys")
        and value.get("items", {}).get("type") == "string"
        and f"{name}.{field}" not in NOT_ITEM_KEYS
    ]

    assert lists_of_keys == []
