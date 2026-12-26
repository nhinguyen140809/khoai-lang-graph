"""Where the items of an artifact stand: their parents, their order, and how they move."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.change_sets.changes import ItemMoved, Placement
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError, RuleName
from khoailanggraph.modules.artifacts.domain.rules.placement_rules import MAX_SECTION_DEPTH
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from support.change_sets import (
    ANALYSIS,
    BACKLOG,
    RAW,
    SECTION,
    STORY,
    SavedProject,
    backlog_content,
    change_set_over,
    places,
    raw_content,
    section_content,
)
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.shared.kernel.aggregate_ids import ItemId

# The change reason that these changes are written with.
REWORK = ChangeReason.REWORK


@pytest.fixture
def saved() -> SavedProject:
    """An analysis: three raw requirements, then a section with one in it, and an empty section."""
    project = SavedProject()
    for key in ("RAW-001", "RAW-002", "RAW-003"):
        project.add_raw(key)
    project.add_section("SEC-001")
    project.add_item("RAW-004", RAW, raw_content("RAW-004"), parent="SEC-001")
    project.add_section("SEC-002")
    return project


@pytest.fixture
def changes(saved: SavedProject) -> ChangeSet:
    return change_set_over(saved)


def _refused_rules(changes: ChangeSet, item_key: str, parent_id: ItemId | None) -> set[RuleName]:
    before = changes.changes
    with pytest.raises(IntegrityError) as refused:
        changes.move_item(item_id_of(item_key), parent_id, reason=REWORK)
    assert changes.changes == before
    return {violation.rule for violation in refused.value.violations}


# - the parent of a new item -


def test_a_new_item_comes_last_under_its_parent(changes: ChangeSet) -> None:
    added = changes.add_item(
        artifact_id_of(ANALYSIS), RAW, raw_content("new"), item_id_of("SEC-001")
    )

    assert places(changes, ANALYSIS, item_id_of("SEC-001")) == ["RAW-004", added.key]


@pytest.mark.parametrize("parent_id", ["nowhere", "EP-001", "RAW-001"])
def test_an_item_under_a_wrong_parent_is_refused(
    saved: SavedProject, changes: ChangeSet, parent_id: str
) -> None:
    """The parent does not exist, is in another artifact, or is of a kind that holds no items."""
    saved.add_backlog_item("EP-001", "epic")

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("new"), item_id_of(parent_id))

    assert {entry.rule for entry in refused.value.violations} == {RuleName.PARENT_ITEM}
    assert changes.changes == ()


@pytest.mark.parametrize(
    ("item_type", "parent_type", "is_allowed"),
    [
        ("user_story", "epic", True),
        ("user_story", "user_story", False),
        ("epic", "epic", False),
        ("epic", "user_story", False),
    ],
)
def test_only_a_story_goes_into_an_epic(
    saved: SavedProject, changes: ChangeSet, item_type: str, parent_type: str, *, is_allowed: bool
) -> None:
    saved.add_backlog_item("parent", parent_type)
    content = backlog_content("new", item_type)

    if is_allowed:
        assert changes.add_item(
            artifact_id_of(BACKLOG), STORY, content, item_id_of("parent")
        ).parent_id == item_id_of("parent")
        return
    with pytest.raises(IntegrityError):
        changes.add_item(artifact_id_of(BACKLOG), STORY, content, item_id_of("parent"))


def test_nothing_new_goes_under_a_superseded_parent(
    saved: SavedProject, changes: ChangeSet
) -> None:
    saved.add_backlog_item("EP-001", "epic")
    changes.supersede_item(item_id_of("EP-001"))

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(
            artifact_id_of(BACKLOG), STORY, backlog_content("new"), item_id_of("EP-001")
        )

    assert {entry.rule for entry in refused.value.violations} == {RuleName.CURRENT_ITEM}


# - moving -


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (1, ["RAW-002", "RAW-001", "RAW-003", "SEC-001", "SEC-002"]),
        (3, ["RAW-001", "RAW-003", "RAW-002", "SEC-001", "SEC-002"]),
        (99, ["RAW-001", "RAW-003", "SEC-001", "SEC-002", "RAW-002"]),
        (None, ["RAW-001", "RAW-003", "SEC-001", "SEC-002", "RAW-002"]),
    ],
)
def test_an_item_moves_among_its_siblings(
    changes: ChangeSet, position: int | None, expected: list[str]
) -> None:
    changes.move_item(item_id_of("RAW-002"), None, position, reason=REWORK)

    assert places(changes, ANALYSIS) == expected
    assert [
        item.position for item in changes.entries.items_under(artifact_id_of(ANALYSIS), None)
    ] == [
        1,
        2,
        3,
        4,
        5,
    ]


def test_an_item_keeps_its_key_when_it_moves_under_another_parent(changes: ChangeSet) -> None:
    moved = changes.move_item(
        item_id_of("RAW-003"), item_id_of("SEC-001"), 1, reason=REWORK, expected_version=1
    )

    assert (moved.key, moved.version, moved.parent_id) == ("RAW-003", 2, item_id_of("SEC-001"))
    assert places(changes, ANALYSIS, item_id_of("SEC-001")) == ["RAW-003", "RAW-004"]
    assert places(changes, ANALYSIS) == ["RAW-001", "RAW-002", "SEC-001", "SEC-002"]


def test_a_move_tells_every_item_that_stands_somewhere_else(changes: ChangeSet) -> None:
    changes.move_item(item_id_of("RAW-002"), None, 1, reason=REWORK)

    assert changes.changes == (
        ItemMoved(
            item_id_of("RAW-002"),
            (Placement(item_id_of("RAW-002"), None, 1), Placement(item_id_of("RAW-001"), None, 2)),
            REWORK,
        ),
    )
    assert changes.entries.item(item_id_of("RAW-003")).version == 1
    assert changes.entries.artifact(artifact_id_of(ANALYSIS)).version == 2


def test_an_item_that_is_there_already_does_not_move(changes: ChangeSet) -> None:
    changes.move_item(item_id_of("RAW-002"), None, 2, reason=REWORK)

    assert changes.changes == ()


def test_a_section_takes_what_it_holds_with_it(changes: ChangeSet) -> None:
    changes.move_item(item_id_of("SEC-001"), item_id_of("SEC-002"), reason=REWORK)

    assert places(changes, ANALYSIS, item_id_of("SEC-002")) == ["SEC-001"]
    assert places(changes, ANALYSIS, item_id_of("SEC-001")) == ["RAW-004"]


def test_a_section_does_not_go_into_itself(changes: ChangeSet) -> None:
    changes.move_item(item_id_of("SEC-002"), item_id_of("SEC-001"), reason=REWORK)

    assert _refused_rules(changes, "SEC-001", item_id_of("SEC-001")) == {RuleName.TREE}
    assert _refused_rules(changes, "SEC-001", item_id_of("SEC-002")) == {RuleName.TREE}


def test_an_item_does_not_move_to_a_wrong_parent(saved: SavedProject, changes: ChangeSet) -> None:
    saved.add_backlog_item("EP-001", "epic")

    for parent_key in ("nowhere", "EP-001", "RAW-002"):
        assert _refused_rules(changes, "RAW-001", item_id_of(parent_key)) == {RuleName.PARENT_ITEM}


def test_a_superseded_item_does_not_move(changes: ChangeSet) -> None:
    changes.supersede_item(item_id_of("RAW-001"))

    assert _refused_rules(changes, "RAW-001", item_id_of("SEC-001")) == {RuleName.CURRENT_ITEM}


def test_sections_go_only_so_deep(changes: ChangeSet) -> None:
    deepest = None
    for level in range(MAX_SECTION_DEPTH):
        deepest = changes.add_item(
            artifact_id_of(ANALYSIS), SECTION, section_content(f"{level}"), deepest
        ).id
    assert (
        changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("new"), deepest).parent_id
        == deepest
    )

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(artifact_id_of(ANALYSIS), SECTION, section_content("too deep"), deepest)

    assert {entry.rule for entry in refused.value.violations} == {RuleName.TREE}
    assert _refused_rules(changes, "SEC-001", deepest) == {RuleName.TREE}


def test_a_move_counts_and_numbers_only_the_current_items(changes: ChangeSet) -> None:
    """A rewritten item and the one it superseded share a place; the move leaves the old one be."""
    new = changes.rewrite_item(item_id_of("RAW-002"), raw_content("Better"), reason=REWORK)
    old = changes.entries.item(item_id_of("RAW-002"))
    made = len(changes.changes)

    changes.move_item(item_id_of("RAW-001"), None, 2, reason=REWORK)

    current = [
        (item.key, item.position)
        for item in changes.entries.items_under(artifact_id_of(ANALYSIS), None)
        if item.review_status != ReviewStatus.SUPERSEDED
    ]
    assert current == [
        (new.key, 1),
        ("RAW-001", 2),
        ("RAW-003", 3),
        ("SEC-001", 4),
        ("SEC-002", 5),
    ]
    assert changes.entries.item(item_id_of("RAW-002")) == old
    (moved,) = changes.changes[made:]
    assert isinstance(moved, ItemMoved)
    assert "RAW-002" not in {place.item_id for place in moved.placements}
