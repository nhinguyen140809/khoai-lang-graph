"""The changes of a step before they are saved: artifacts, and what an item says."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ArtifactCreated,
    ItemAdded,
    ItemChanged,
)
from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError, RuleName, StaleItemError
from khoailanggraph.modules.artifacts.domain.kinds.links import SUPERSEDES
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind
from support.change_sets import (
    ANALYSIS,
    ASSUMPTION,
    CATALOG,
    MESSAGE,
    OTHER_PROJECT,
    PERSONA,
    PLAN,
    PROJECT,
    RAW,
    REPORT_CONTENT,
    SECTION,
    TRANSCRIPT,
    TRANSCRIPT_CONTENT,
    SavedProject,
    assumption_content,
    change_set_over,
    message_content,
    raw_content,
    section_content,
)
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet

# The change reason that these changes are written with.
REWORK = ChangeReason.REWORK


@pytest.fixture
def saved() -> SavedProject:
    """An analysis with two raw requirements and an assumption, and a persona."""
    project = SavedProject()
    project.add_raw("RAW-001")
    project.add_raw("RAW-002")
    project.add_item("ASM-001", ASSUMPTION, assumption_content("Payment"))
    project.add_item("PER-001", PERSONA, {"name": "Lan"}, artifact_id=artifact_id_of(CATALOG))
    return project


@pytest.fixture
def changes(saved: SavedProject) -> ChangeSet:
    return change_set_over(saved)


def _rules_of(refused: pytest.ExceptionInfo[IntegrityError]) -> set[RuleName]:
    return {violation.rule for violation in refused.value.violations}


# - artifacts -


def test_a_new_artifact_is_read_before_it_is_saved(changes: ChangeSet) -> None:
    created = changes.create_artifact(
        PROJECT,
        TRANSCRIPT,
        title="Lan",
        content=TRANSCRIPT_CONTENT,
        subject_id=item_id_of("PER-001"),
    )

    assert changes.entries.newest_artifact(PROJECT, TRANSCRIPT, item_id_of("PER-001")) == created
    assert changes.changes == (ArtifactCreated(created),)


def test_a_second_artifact_of_a_kind_that_is_only_once_is_refused(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.create_artifact(PROJECT, ANALYSIS, title="Another", content={})

    assert _rules_of(refused) == {RuleName.ONE_ARTIFACT}


def test_a_persona_has_one_transcript(saved: SavedProject, changes: ChangeSet) -> None:
    saved.add_item("PER-002", PERSONA, {"name": "Minh"}, artifact_id=artifact_id_of(CATALOG))
    for persona in ("PER-001", "PER-002"):
        changes.create_artifact(
            PROJECT,
            TRANSCRIPT,
            title=persona,
            content=TRANSCRIPT_CONTENT,
            subject_id=item_id_of(persona),
        )

    with pytest.raises(IntegrityError) as refused:
        changes.create_artifact(
            PROJECT,
            TRANSCRIPT,
            title="Again",
            content=TRANSCRIPT_CONTENT,
            subject_id=item_id_of("PER-001"),
        )

    assert _rules_of(refused) == {RuleName.ONE_ARTIFACT}


def test_a_kind_that_a_project_has_many_of_may_come_again(changes: ChangeSet) -> None:
    kind = ArtifactKind("validation_report")
    first, second = (
        changes.create_artifact(PROJECT, kind, title="Report", content=REPORT_CONTENT)
        for _ in range(2)
    )

    assert first.id != second.id


@pytest.mark.parametrize(
    ("kind", "subject_id"),
    [
        (TRANSCRIPT, None),
        (TRANSCRIPT, "nowhere"),
        (TRANSCRIPT, "RAW-001"),
        (TRANSCRIPT, "of-another-project"),
        (ArtifactKind("research_corpus"), "PER-001"),
    ],
)
def test_an_artifact_is_about_what_its_kind_says(
    saved: SavedProject, changes: ChangeSet, kind: ArtifactKind, subject_id: str | None
) -> None:
    saved.add_item(
        "of-another-project",
        PERSONA,
        {},
        artifact_id=artifact_id_of("elsewhere"),
        project_id=OTHER_PROJECT,
    )

    with pytest.raises(IntegrityError) as refused:
        changes.create_artifact(
            PROJECT,
            kind,
            title="New",
            content={},
            subject_id=None if subject_id is None else item_id_of(subject_id),
        )

    assert _rules_of(refused) == {RuleName.SUBJECT_ITEM}


def test_a_superseded_persona_is_not_interviewed(changes: ChangeSet) -> None:
    changes.supersede_item(item_id_of("PER-001"))

    with pytest.raises(IntegrityError) as refused:
        changes.create_artifact(
            PROJECT,
            TRANSCRIPT,
            title="Lan",
            content=TRANSCRIPT_CONTENT,
            subject_id=item_id_of("PER-001"),
        )

    assert _rules_of(refused) == {RuleName.CURRENT_ITEM}


def test_a_kind_that_the_definition_does_not_have_is_an_error(changes: ChangeSet) -> None:
    with pytest.raises(ValueError, match="unknown artifact kind"):
        changes.create_artifact(PROJECT, ArtifactKind("poem"), title="Poem", content={})


def test_an_artifact_with_a_wrong_field_is_refused(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.change_artifact(artifact_id_of(PLAN), {"mood": "good"})

    assert RuleName.CONTENT in _rules_of(refused)


def test_an_artifact_takes_only_values_of_the_plan(saved: SavedProject) -> None:
    catalog: dict[str, object] = {
        "selection_rationale": "They book most.",
        "stakeholder_groups": [],
        "uncovered_stakeholder_types": ["student"],
    }
    catalog_id = artifact_id_of(CATALOG)
    saved.artifacts[catalog_id] = replace(saved.artifacts[catalog_id], content=catalog)
    changes = change_set_over(saved)

    with pytest.raises(IntegrityError) as refused:
        changes.change_artifact(artifact_id_of(CATALOG), {"uncovered_stakeholder_types": ["pilot"]})

    assert _rules_of(refused) == {RuleName.PLAN_VALUES}


def test_an_artifact_that_says_the_same_does_not_change(changes: ChangeSet) -> None:
    changes.summarize_artifact(artifact_id_of(ANALYSIS), "Short.")
    before = changes.changes

    changes.summarize_artifact(artifact_id_of(ANALYSIS), "Short.")
    changes.change_artifact(artifact_id_of(PLAN), {"topics": ["Matching"]})

    assert changes.changes == before


def test_approving_an_artifact_approves_its_drafts_only(
    saved: SavedProject, changes: ChangeSet
) -> None:
    assumption = item_id_of("ASM-001")
    saved.items[assumption] = replace(saved.items[assumption], review_status=ReviewStatus.REJECTED)
    changes.supersede_item(item_id_of("RAW-002"))

    approved = changes.approve_artifact(artifact_id_of(ANALYSIS))

    assert approved.review_status == ReviewStatus.APPROVED
    assert {
        item.key: item.review_status for item in changes.entries.items_of(artifact_id_of(ANALYSIS))
    } == {
        "RAW-001": ReviewStatus.APPROVED,
        "RAW-002": ReviewStatus.SUPERSEDED,
        "ASM-001": ReviewStatus.REJECTED,
    }


def test_approving_an_approved_artifact_with_no_draft_changes_nothing(
    saved: SavedProject, changes: ChangeSet
) -> None:
    artifact_id = artifact_id_of(ANALYSIS)
    changes.approve_artifact(artifact_id)
    approved = changes.entries.artifact(artifact_id)
    recorded = changes.changes

    again = changes.approve_artifact(artifact_id)

    assert again == approved
    assert changes.changes == recorded


# - items -


def test_a_new_item_is_read_with_the_saved_ones(changes: ChangeSet) -> None:
    added = changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("third"))

    assert (added.key, added.position) == ("RAW-101", 4)
    assert changes.entries.items_of(artifact_id_of(ANALYSIS))[-1] == added
    assert changes.entries.artifact(artifact_id_of(ANALYSIS)).version == 2
    assert changes.changes == (ItemAdded(added),)


def test_a_message_of_an_interview_is_numbered_in_it(changes: ChangeSet) -> None:
    transcript = changes.create_artifact(
        PROJECT,
        TRANSCRIPT,
        title="Lan",
        content=TRANSCRIPT_CONTENT,
        subject_id=item_id_of("PER-001"),
    )

    keys = [
        changes.add_item(transcript.id, MESSAGE, message_content(words)).key
        for words in ("Hello.", "Hi.")
    ]

    assert keys == ["PER-001#1", "PER-001#2"]


@pytest.mark.parametrize(
    ("kind", "rule"),
    [
        (PERSONA, RuleName.ITEM_IN_ARTIFACT),
        (ItemKind("poem"), RuleName.ITEM_IN_ARTIFACT),
    ],
)
def test_an_item_of_a_kind_that_the_artifact_does_not_hold_is_refused(
    changes: ChangeSet, kind: ItemKind, rule: RuleName
) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.add_item(artifact_id_of(ANALYSIS), kind, {})

    assert _rules_of(refused) == {rule}


def test_a_transcript_holds_no_sections(changes: ChangeSet) -> None:
    transcript = changes.create_artifact(
        PROJECT,
        TRANSCRIPT,
        title="Lan",
        content=TRANSCRIPT_CONTENT,
        subject_id=item_id_of("PER-001"),
    )

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(transcript.id, SECTION, section_content("Part"))

    assert _rules_of(refused) == {RuleName.ITEM_IN_ARTIFACT}


def test_a_new_item_takes_only_values_of_the_plan(changes: ChangeSet) -> None:
    allowed = changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("third", "Matching"))
    assert allowed.kind == RAW

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("fourth", "Payment"))

    assert _rules_of(refused) == {RuleName.PLAN_VALUES}


def test_a_refused_item_is_left_out_and_the_others_stay(changes: ChangeSet) -> None:
    kept = changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("third"))

    with pytest.raises(IntegrityError) as refused:
        changes.add_item(artifact_id_of(ANALYSIS), RAW, {"title": "no statement"})

    assert _rules_of(refused) == {RuleName.CONTENT}
    assert changes.changes == (ItemAdded(kept),)


def test_what_happened_to_an_item_changes_on_the_item(changes: ChangeSet) -> None:
    changed = changes.change_item(
        item_id_of("ASM-001"),
        {"validation_status": "confirmed"},
        reason=REWORK,
        expected_version=1,
    )

    assert (changed.key, changed.version) == ("ASM-001", 2)
    assert changed.content == assumption_content("Payment", "confirmed")
    assert changes.changes == (
        ItemChanged(item_id_of("ASM-001"), {"validation_status": "confirmed"}, REWORK, 1),
    )


def test_an_item_keeps_its_words(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.change_item(
            item_id_of("ASM-001"),
            {"title": "Other", "validation_status": "confirmed"},
            reason=REWORK,
        )

    assert _rules_of(refused) == {RuleName.KEEPS_WORDS}
    assert changes.changes == ()


def test_a_status_that_does_not_exist_is_refused(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.change_item(item_id_of("ASM-001"), {"validation_status": "maybe"}, reason=REWORK)

    assert _rules_of(refused) == {RuleName.CONTENT}


def test_the_words_an_item_already_holds_are_no_change(changes: ChangeSet) -> None:
    changes.change_item(item_id_of("RAW-001"), raw_content("RAW-001"), reason=REWORK)

    assert changes.changes == ()


def test_a_superseded_item_does_not_change(changes: ChangeSet) -> None:
    changes.supersede_item(item_id_of("ASM-001"))

    with pytest.raises(IntegrityError) as refused:
        changes.change_item(
            item_id_of("ASM-001"), {"validation_status": "confirmed"}, reason=REWORK
        )

    assert _rules_of(refused) == {RuleName.CURRENT_ITEM}


def test_every_change_of_an_older_version_is_refused(saved: SavedProject) -> None:
    """Somebody saved a newer version after the item was read."""
    assumption = item_id_of("ASM-001")
    saved.items[assumption] = replace(saved.items[assumption], version=2)
    changes = change_set_over(saved)
    before = changes.changes

    with pytest.raises(StaleItemError):
        changes.change_item(
            item_id_of("ASM-001"),
            {"validation_status": "unverified"},
            reason=REWORK,
            expected_version=1,
        )
    with pytest.raises(StaleItemError):
        changes.rewrite_item(
            item_id_of("ASM-001"), assumption_content("Other"), reason=REWORK, expected_version=1
        )
    with pytest.raises(StaleItemError):
        changes.move_item(item_id_of("ASM-001"), None, 1, reason=REWORK, expected_version=1)
    with pytest.raises(StaleItemError):
        changes.supersede_item(item_id_of("ASM-001"), expected_version=1)

    assert changes.changes == before


def test_an_own_change_does_not_make_the_version_that_was_read_older(changes: ChangeSet) -> None:
    changes.change_item(item_id_of("ASM-001"), {"validation_status": "confirmed"}, reason=REWORK)

    rewritten = changes.rewrite_item(
        item_id_of("ASM-001"), assumption_content("Other"), reason=REWORK, expected_version=1
    )

    assert rewritten.key != "ASM-001"


def test_an_item_that_does_not_exist_is_an_error(changes: ChangeSet) -> None:
    with pytest.raises(KeyError):
        changes.change_item(item_id_of("nowhere"), {}, reason=REWORK)


def test_cleared_changes_leave_what_is_saved(saved: SavedProject, changes: ChangeSet) -> None:
    changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("third"))
    changes.supersede_item(item_id_of("RAW-001"))

    changes.clear()

    assert changes.changes == ()
    assert changes.entries.items_of(artifact_id_of(ANALYSIS)) == saved.items_of(
        artifact_id_of(ANALYSIS)
    )


@pytest.mark.parametrize(
    "content",
    [section_content("How a member books"), {"title": "Booking", "introduction": "The rules."}],
)
def test_a_section_written_again_keeps_its_key_and_the_items_inside_it(
    changes: ChangeSet, content: dict[str, object]
) -> None:
    """A section has no trace link or quote that a new item would have to keep apart."""
    section = changes.add_item(artifact_id_of(ANALYSIS), SECTION, section_content("Booking"))
    inside = changes.add_item(artifact_id_of(ANALYSIS), RAW, raw_content("third"), section.id)

    rewritten = changes.rewrite_item(section.id, content, reason=REWORK)

    assert (rewritten.id, rewritten.key) == (section.id, section.key)
    assert rewritten.content == content
    assert changes.entries.item(inside.id).parent_id == section.id


def test_a_section_is_never_superseded_and_the_refusal_says_what_to_do(
    changes: ChangeSet,
) -> None:
    old = changes.add_item(artifact_id_of(ANALYSIS), SECTION, section_content("Booking"))
    new = changes.add_item(artifact_id_of(ANALYSIS), SECTION, section_content("Bookings"))

    with pytest.raises(IntegrityError) as refused:
        changes.add_link(LinkEntry(SUPERSEDES, new.id, old.id))

    assert RuleName.LINK_ENDPOINTS in _rules_of(refused)
    assert "change its introduction or title in place instead" in str(refused.value)
