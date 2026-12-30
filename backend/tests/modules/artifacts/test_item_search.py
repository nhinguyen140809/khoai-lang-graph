"""The search of the items of a project by their words: which parts of an item it reads, and the
use case over its two ports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.modules.artifacts.application.item_search import (
    ItemSearchCandidates,
    ProjectItemSearch,
)
from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
from khoailanggraph.modules.artifacts.domain.item_search import (
    KEY_FIELD,
    KEY_WEIGHT,
    TEXT_FIELD_WEIGHT,
    TITLE_WEIGHT,
    ItemSearchQuery,
    ItemTextField,
    searchable_text_of,
)
from khoailanggraph.modules.artifacts.infrastructure.keyword_item_ranker import KeywordItemRanker
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import Mapping

PROJECT = ProjectId(uuid4())
ARTIFACT = ArtifactId(uuid4())
REQUIREMENT = ItemKind("spec_requirement")
SOURCE = ItemKind("source_document")
_EXCERPT_CHARS = 80


def _item(kind: ItemKind, key: str, content: Mapping[str, object]) -> ItemEntry:
    return ItemEntry(ItemId(uuid4()), PROJECT, ARTIFACT, kind, key, content)


@dataclass
class _ItemsInMemory(ItemSearchCandidates):
    """Every item of the kinds of the query, by key, as the adapter that reads them all does."""

    items: list[ItemEntry] = field(default_factory=list)

    async def candidate_items(
        self, project_id: ProjectId, query: ItemSearchQuery
    ) -> list[ItemEntry]:
        return sorted(
            (
                item
                for item in self.items
                if item.project_id == project_id and query.searches(item.kind)
            ),
            key=lambda item: item.key,
        )


def _search(items: list[ItemEntry]) -> ProjectItemSearch:
    return ProjectItemSearch(_ItemsInMemory(items), KeywordItemRanker())


def test_an_item_is_read_by_its_key_its_title_and_its_written_fields() -> None:
    item = _item(
        REQUIREMENT,
        "REQ-001",
        {
            "title": "Book a room",
            "statement": "Students book a study room.",
            "priority": "must",
            "acceptance_criteria": ["A room is held", "A mail is sent"],
        },
    )

    text = searchable_text_of(item)

    assert text.text_id == str(item.id)
    assert text.fields == (
        ItemTextField(KEY_FIELD, "REQ-001", KEY_WEIGHT),
        ItemTextField("title", "Book a room", TITLE_WEIGHT),
        ItemTextField("statement", "Students book a study room.", TEXT_FIELD_WEIGHT),
        ItemTextField("acceptance_criteria", "A room is held\nA mail is sent", TEXT_FIELD_WEIGHT),
    )


async def test_the_search_gives_the_best_items_first_and_counts_every_match() -> None:
    items = [
        _item(REQUIREMENT, "REQ-001", {"title": "Export", "statement": "A room list."}),
        _item(REQUIREMENT, "REQ-002", {"title": "Room booking", "statement": "Book a room."}),
        _item(REQUIREMENT, "REQ-003", {"title": "Opening hours", "statement": "Rooms open at 8."}),
        _item(REQUIREMENT, "REQ-004", {"title": "Login", "statement": "Sign in."}),
    ]

    found = await _search(items)(
        PROJECT, ItemSearchQuery(text="room"), max_items=2, max_excerpt_chars=_EXCERPT_CHARS
    )

    assert [match.item.key for match in found.items] == ["REQ-002", "REQ-001"]
    assert found.match_count == 3
    assert found.items[0].matched_field == "title"
    assert found.items[0].match_excerpt == "Room booking"


async def test_the_search_reads_only_the_kinds_of_the_query() -> None:
    items = [
        _item(REQUIREMENT, "REQ-001", {"title": "Room booking"}),
        _item(SOURCE, "SRC-001", {"title": "Room booking in libraries"}),
    ]

    found = await _search(items)(
        PROJECT,
        ItemSearchQuery(text="room", kinds=frozenset({SOURCE})),
        max_items=5,
        max_excerpt_chars=_EXCERPT_CHARS,
    )

    assert [match.item.key for match in found.items] == ["SRC-001"]


async def test_the_whole_text_of_a_source_is_not_searched() -> None:
    items = [
        _item(
            SOURCE, "SRC-001", {"title": "A forum thread", "text": "the caretaker opens the hall"}
        )
    ]

    found = await _search(items)(
        PROJECT, ItemSearchQuery(text="caretaker"), max_items=5, max_excerpt_chars=_EXCERPT_CHARS
    )

    assert found.items == ()
