"""What an agent writes in a round of rework, against the items that the document already has."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow import RunLimitError, StagedEntryReader
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import live_items
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.step_changes import StepChanges
from khoailanggraph.shared.kernel.aggregate_ids import parse_item_id
from khoailanggraph.shared.types.errors import ErrorCode
from support.change_sets import (
    ANALYSIS,
    ASSUMPTION,
    PROJECT,
    RAW,
    SavedProject,
    assumption_content,
    change_set_over,
    places,
    raw_content,
)
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow import ItemRef


class _Rework:
    """A writer over an analysis with three raw requirements and an assumption."""

    def __init__(self) -> None:
        saved = SavedProject()
        for key in ("RAW-001", "RAW-002", "RAW-003"):
            saved.add_raw(key)
        saved.add_item("ASM-001", ASSUMPTION, assumption_content("Payment"))
        self.saved = saved
        self.changes = change_set_over(saved)
        entries = StagedEntryReader(self.changes.entries)
        self.known: dict[str, ItemRef] = {}
        current = live_items(entries, entries.read_artifact(str(PROJECT), ANALYSIS))
        analysis_id = str(artifact_id_of(ANALYSIS))
        self.drafts = DraftWriter(StepChanges(self.changes), analysis_id, current, self.known)

    def current_keys(self) -> list[str]:
        superseded = {
            item.key
            for item in self.changes.entries.items_of(artifact_id_of(ANALYSIS))
            if item.review_status == ReviewStatus.SUPERSEDED
        }
        return [key for key in places(self.changes, ANALYSIS) if key not in superseded]


@pytest.fixture
def rework() -> _Rework:
    return _Rework()


def test_a_draft_with_a_ref_of_its_own_is_a_new_item(rework: _Rework) -> None:
    item = rework.drafts.write(RAW, raw_content("New"), ref="RAW-9")

    assert rework.current_keys() == ["RAW-001", "RAW-002", "RAW-003", "ASM-001", item["key"]]
    assert rework.known["RAW-9"] == rework.known[item["key"]] == item


def test_a_draft_that_names_an_item_with_other_words_takes_its_place(rework: _Rework) -> None:
    item = rework.drafts.write(RAW, raw_content("Better"), ref="RAW-002")

    assert rework.current_keys() == ["RAW-001", item["key"], "RAW-003", "ASM-001"]
    assert rework.known["RAW-002"] == item, "what is linked to the old key goes to the new item"


@pytest.mark.parametrize("ref", ["RAW-002", "RAW-9"])
def test_a_draft_that_repeats_an_item_changes_nothing(rework: _Rework, ref: str) -> None:
    """The draft names the item, or only carries the same words."""
    item = rework.drafts.write(RAW, raw_content("RAW-002"), ref=ref)

    assert (item["key"], item["version"]) == ("RAW-002", 1)
    assert rework.changes.changes == ()
    assert rework.known[ref]["item_id"] == str(item_id_of("RAW-002"))


def test_a_draft_with_the_title_of_an_item_writes_that_item_again(rework: _Rework) -> None:
    rework.drafts.write(RAW, raw_content("  raw-002 "), ref="RAW-9")

    assert len(rework.current_keys()) == 4
    assert "RAW-002" not in rework.current_keys()


def test_a_draft_without_a_title_is_not_taken_for_another(rework: _Rework) -> None:
    assert rework.drafts.written_again(RAW, "RAW-9", "") is None


def test_an_item_of_another_kind_is_not_written_again(rework: _Rework) -> None:
    assert rework.drafts.written_again(ASSUMPTION, "RAW-001", "RAW-001") is None


def test_a_status_alone_keeps_the_item(rework: _Rework) -> None:
    item = rework.drafts.write(
        ASSUMPTION, assumption_content("Payment", "confirmed"), ref="ASM-001"
    )

    assert (item["key"], item["version"]) == ("ASM-001", 2)


def test_a_new_item_that_replaces_others_stands_where_the_first_stood(rework: _Rework) -> None:
    item = rework.drafts.write(
        RAW, raw_content("RAW-002"), ref="RAW-9", supersedes=["RAW-002", "RAW-003"]
    )

    assert rework.current_keys() == ["RAW-001", item["key"], "ASM-001"]
    assert rework.known["RAW-002"] == rework.known["RAW-003"] == item


def test_an_item_that_is_written_again_may_replace_others_too(rework: _Rework) -> None:
    item = rework.drafts.write(
        RAW, raw_content("Both"), ref="RAW-001", supersedes=["RAW-001", "RAW-002"]
    )

    assert rework.current_keys() == [item["key"], "RAW-003", "ASM-001"]


def test_an_item_is_split_into_two(rework: _Rework) -> None:
    """Both parts take the place of the item, whichever way the agent says it."""
    first = rework.drafts.write(RAW, raw_content("One half"), ref="RAW-002")
    second = rework.drafts.write(RAW, raw_content("Other half"), ref="RAW-002")
    third = rework.drafts.write(RAW, raw_content("Rest"), ref="RAW-9", supersedes=["RAW-002"])

    parts = [item["key"] for item in (first, second, third)]
    assert set(rework.current_keys()) == {"RAW-001", *parts, "RAW-003", "ASM-001"}
    assert rework.current_keys()[0] == "RAW-001"
    assert rework.current_keys()[-2:] == ["RAW-003", "ASM-001"]
    assert [
        [
            link.target_id
            for link in rework.changes.entries.links_from(parse_item_id(part["item_id"]))
        ]
        for part in (first, second, third)
    ] == [[item_id_of("RAW-002")]] * 3


def test_a_key_that_the_document_does_not_have_is_left_alone(rework: _Rework) -> None:
    item = rework.drafts.write(RAW, raw_content("New"), ref="RAW-9", supersedes=["RAW-777"])

    assert len(rework.current_keys()) == 5
    assert rework.changes.entries.links_from(item_id_of(item["item_id"])) == []


def test_an_item_that_somebody_else_changed_stops_the_step(rework: _Rework) -> None:
    """A newer version was saved after the step read the item."""
    assumption = item_id_of("ASM-001")
    rework.saved.items[assumption] = replace(rework.saved.items[assumption], version=2)

    with pytest.raises(RunLimitError) as stopped:
        rework.drafts.write(ASSUMPTION, assumption_content("Other"), ref="ASM-001")

    assert stopped.value.code == ErrorCode.ITEM_CONFLICT
