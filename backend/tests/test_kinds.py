"""The kinds and the link types that the nodes name are the ones the definition declares."""

from __future__ import annotations

import pytest

from khoailanggraph.agents.requirements_engineering import definition, kinds
from khoailanggraph.agents.requirements_engineering.closed_fields import NO_STAGE
from khoailanggraph.domain.entries import ArtifactKind, ItemKind, LinkType

NAMED = {name: value for name, value in vars(kinds).items() if name.isupper()}


@pytest.mark.parametrize("name", sorted(NAMED))
def test_a_kind_that_a_node_names_is_declared_by_the_definition(name: str) -> None:
    declared: dict[str, str] = {
        **dict.fromkeys(map(ArtifactKind, definition.artifact_kinds()), "artifact kind"),
        **dict.fromkeys(map(ItemKind, definition.item_kinds()), "item kind"),
        **dict.fromkeys(map(LinkType, definition.link_types()), "link type"),
    }

    assert NAMED[name] in declared, f"{name} = {NAMED[name]!r} is not in the definition"


def test_the_category_for_no_stage_is_a_value_of_the_category_list() -> None:
    lists = definition.DEFINITION["value_lists"]
    (categories,) = [entry for entry in lists if entry["key"] == "validation_category"]
    assert NO_STAGE in [value["key"] for value in categories["values"]]
