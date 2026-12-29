"""How the items of each kind are numbered, as the schemas of the kinds say it."""

from __future__ import annotations

from itertools import combinations

import pytest

from khoailanggraph.modules.artifacts.domain.kinds.keys import (
    ItemPlace,
    SchemaItemKeys,
    key_prefixes,
    keys_in,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind
from support.change_sets import (
    MESSAGE,
    OTHER_PROJECT,
    PROJECT,
    RAW,
    STORY,
    backlog_content,
    message_content,
    raw_content,
)
from support.in_memory_entries import InMemoryKeyNumbers

ITEM_KINDS = [ItemKind(kind) for kind in wf.latest_definition().documents.item_kinds()]
PLACE = ItemPlace(PROJECT, items_before=0)


@pytest.fixture
def keys() -> SchemaItemKeys:
    return SchemaItemKeys(InMemoryKeyNumbers())


def test_a_kind_is_counted_in_each_project(keys: SchemaItemKeys) -> None:
    given = [
        keys.next_key(RAW, raw_content("Search"), ItemPlace(project, items_before=9))
        for project in (PROJECT, PROJECT, OTHER_PROJECT)
    ]

    assert given == ["RAW-001", "RAW-002", "RAW-001"]


def test_an_epic_and_a_story_share_a_count(keys: SchemaItemKeys) -> None:
    given = [
        keys.next_key(STORY, backlog_content("Booking", item_type), PLACE)
        for item_type in ("epic", "user_story", "epic")
    ]

    assert given == ["EP-001", "US-002", "EP-003"]


def test_keys_given_back_are_given_again_to_the_same_work(keys: SchemaItemKeys) -> None:
    def work() -> list[str]:
        return [keys.next_key(RAW, raw_content(title), PLACE) for title in ("Search", "Book")]

    first = work()
    keys.give_back()

    assert work() == first == ["RAW-001", "RAW-002"]


def test_a_message_is_numbered_inside_its_persona(keys: SchemaItemKeys) -> None:
    place = ItemPlace(PROJECT, items_before=4, subject_key="PER-002")

    assert keys.next_key(MESSAGE, message_content("Hello."), place) == "PER-002#5"


def test_a_message_without_a_persona_has_no_key(keys: SchemaItemKeys) -> None:
    with pytest.raises(ValueError, match="about"):
        keys.next_key(MESSAGE, message_content("Hello."), PLACE)


def test_a_key_tells_the_kind_of_its_item() -> None:
    for one, other in combinations(ITEM_KINDS, 2):
        assert not set(key_prefixes(one)) & set(key_prefixes(other))


def test_every_kind_is_numbered_in_some_way() -> None:
    assert [kind for kind in ITEM_KINDS if not key_prefixes(kind)] == [MESSAGE]


def test_the_keys_of_every_kind_are_found_in_a_text() -> None:
    prefixes = [prefix for kind in ITEM_KINDS for prefix in key_prefixes(kind)]
    named = [f"{prefix}-007" for prefix in prefixes]

    assert keys_in(" ".join(named)) == named
