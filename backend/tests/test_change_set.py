"""The changes of a step before they are saved: what they show, and which ones are refused."""

from __future__ import annotations

from dataclasses import replace
from itertools import count

import pytest

from khoailanggraph.agents.requirements_engineering import definition_rules
from khoailanggraph.domain.change_set import ChangeSet, ItemAdded, ItemChanged, LinkAdded
from khoailanggraph.domain.entries import (
    ArtifactEntry,
    ArtifactKind,
    ItemEntry,
    ItemKind,
    LinkEntry,
    LinkType,
)
from khoailanggraph.domain.errors import IntegrityError, StaleItemError
from khoailanggraph.domain.statuses import ReviewStatus
from support.in_memory_entries import InMemoryEntryLookup, InMemoryKeyNumbers

PROJECT = "project-1"
ANALYSIS = ArtifactKind("requirements_analysis")
PLAN = ArtifactKind("elicitation_plan")
RAW = ItemKind("raw_requirement")
SUPERSEDES = LinkType("supersedes")


def _content(title: str) -> dict[str, object]:
    return {"title": title, "statement": f"The user wants the {title} thing.", "topic": None}


def _raw(item_id: str, item_key: str, project_id: str = PROJECT) -> ItemEntry:
    return ItemEntry(item_id, project_id, "analysis", RAW, item_key, _content(item_id))


@pytest.fixture
def saved() -> InMemoryEntryLookup:
    """An analysis with two raw requirements, and a plan with one topic."""
    entries = InMemoryEntryLookup()
    for artifact in (
        ArtifactEntry("analysis", PROJECT, ANALYSIS, "Analysis", content={}),
        ArtifactEntry("plan", PROJECT, PLAN, "Plan", content={"topics": ["Matching"]}),
    ):
        entries.artifacts[artifact.id] = artifact
    for item_id, item_key in (("first", "RAW-001"), ("second", "RAW-002")):
        entries.items[item_id] = _raw(item_id, item_key)
    return entries


@pytest.fixture
def changes(saved: InMemoryEntryLookup) -> ChangeSet:
    ids = count(1)
    return ChangeSet(
        saved,
        definition_rules(),
        InMemoryKeyNumbers({(PROJECT, "RAW"): 2}),
        lambda: f"new-{next(ids)}",
    )


def test_a_new_item_is_read_with_the_saved_ones(changes: ChangeSet) -> None:
    added = changes.add_item("analysis", RAW, _content("third"))

    assert added.key == "RAW-003"
    assert [item.key for item in changes.entries.items_of("analysis")] == [
        "RAW-001",
        "RAW-002",
        "RAW-003",
    ]
    assert changes.entries.artifact("analysis").version == 2
    assert changes.changes == (ItemAdded(added),)


def test_a_changed_item_is_read_as_it_was_changed(changes: ChangeSet) -> None:
    changed = changes.change_item(
        "first", {"topic": "Matching"}, reason="rework", by_user=False, expected_version=1
    )

    assert changed.version == 2
    assert changes.entries.item("first").content == {**_content("first"), "topic": "Matching"}


def test_the_words_an_item_already_holds_are_no_change(changes: ChangeSet) -> None:
    changes.change_item("first", _content("first"), reason="rework", by_user=False)

    assert changes.changes == ()


def test_a_change_of_an_older_version_is_refused(changes: ChangeSet) -> None:
    changes.supersede_item("first")

    with pytest.raises(StaleItemError):
        changes.change_item(
            "first", {"topic": "Matching"}, reason="rework", by_user=False, expected_version=1
        )
    assert not any(isinstance(change, ItemChanged) for change in changes.changes)


def test_a_new_value_that_the_plan_does_not_have_is_refused(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError):
        changes.change_item("first", {"topic": "Payment"}, reason="rework", by_user=False)

    changed = changes.change_item("first", {"topic": "Matching"}, reason="rework", by_user=False)

    assert changed.content["topic"] == "Matching"


def test_an_item_keeps_a_value_that_the_plan_had_before(
    saved: InMemoryEntryLookup, changes: ChangeSet
) -> None:
    """An agent writes the whole content again: the fields it did not change are not refused."""
    before = {**_content("first"), "topic": "Payment"}
    saved.items["first"] = replace(saved.items["first"], content=before)

    changed = changes.change_item(
        "first", {**before, "title": "Shorter"}, reason="rework", by_user=False
    )

    assert (changed.content["title"], changed.content["topic"]) == ("Shorter", "Payment")


@pytest.mark.parametrize("parent_id", ["nowhere", "elsewhere", "first"])
def test_an_item_under_a_wrong_parent_is_refused(
    saved: InMemoryEntryLookup, changes: ChangeSet, parent_id: str
) -> None:
    """The parent does not exist, is in another artifact, or is of a kind that holds no items."""
    section = ItemEntry("elsewhere", PROJECT, "plan", ItemKind("section"), "SEC-001", {})
    saved.items[section.id] = section

    with pytest.raises(IntegrityError):
        changes.add_item("analysis", RAW, _content("third"), parent_id)

    assert changes.changes == ()


def test_a_link_to_an_item_of_another_project_is_refused(
    saved: InMemoryEntryLookup, changes: ChangeSet
) -> None:
    saved.items["other"] = _raw("other", "RAW-001", "project-2")

    with pytest.raises(IntegrityError):
        changes.add_link(LinkEntry(SUPERSEDES, "first", "other"))


def test_a_refused_item_is_left_out_and_the_others_stay(changes: ChangeSet) -> None:
    kept = changes.add_item("analysis", RAW, _content("third"))

    with pytest.raises(IntegrityError):
        changes.add_item("analysis", RAW, {"title": "no statement"})

    assert changes.changes == (ItemAdded(kept),)


def test_a_second_artifact_of_a_kind_that_is_only_once_is_refused(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError):
        changes.create_artifact(PROJECT, ANALYSIS, title="Another", content={})


@pytest.mark.parametrize("is_first_saved", [True, False])
def test_links_that_close_a_loop_are_refused(
    saved: InMemoryEntryLookup, changes: ChangeSet, *, is_first_saved: bool
) -> None:
    first = LinkEntry(SUPERSEDES, "second", "first")
    if is_first_saved:
        saved.links.append(first)
    else:
        changes.add_link(first)

    with pytest.raises(IntegrityError):
        changes.add_link(LinkEntry(SUPERSEDES, "first", "second"))


def test_a_repeated_link_takes_the_place_of_the_saved_one(
    saved: InMemoryEntryLookup, changes: ChangeSet
) -> None:
    saved.links.append(LinkEntry(SUPERSEDES, "second", "first", note="old"))
    again = LinkEntry(SUPERSEDES, "second", "first", note="new")

    changes.add_link(again)

    assert changes.entries.links_from("second") == [again]
    assert changes.changes == (LinkAdded(again),)


def test_approving_an_artifact_approves_its_drafts_only(changes: ChangeSet) -> None:
    changes.supersede_item("second")

    changes.approve_artifact("analysis")

    assert [item.review_status for item in changes.entries.items_of("analysis")] == [
        ReviewStatus.APPROVED,
        ReviewStatus.SUPERSEDED,
    ]


def test_cleared_changes_leave_what_is_saved(
    saved: InMemoryEntryLookup, changes: ChangeSet
) -> None:
    changes.add_item("analysis", RAW, _content("third"))
    changes.supersede_item("first")

    changes.clear()

    assert changes.changes == ()
    assert changes.entries.items_of("analysis") == saved.items_of("analysis")
