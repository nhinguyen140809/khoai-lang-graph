"""The links of a change set, and the items that take the place of others."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemDeleted,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError, RuleName
from khoailanggraph.modules.artifacts.domain.kinds.links import SUPERSEDES
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
from support.change_sets import (
    ANALYSIS,
    ASSUMPTION,
    BACKLOG,
    CONCERNS,
    DEPENDS_ON,
    MESSAGE,
    OTHER_PROJECT,
    RAW,
    STORY,
    SavedProject,
    assumption_content,
    backlog_content,
    change_set_over,
    places,
    raw_content,
)
from support.named_ids import artifact_id_of, item_id_of
from support.quote_cases import CASES

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from support.quote_cases import QuoteCase

# The change reason that these changes are written with.
REWORK = ChangeReason.REWORK


@pytest.fixture
def saved() -> SavedProject:
    """Three raw requirements and an assumption; an epic with a story, and three more stories."""
    project = SavedProject()
    for key in ("RAW-001", "RAW-002", "RAW-003"):
        project.add_raw(key)
    project.add_item("ASM-001", ASSUMPTION, assumption_content("Payment"))
    project.add_backlog_item("EP-001", "epic")
    project.add_backlog_item("US-002", parent="EP-001")
    for key in ("US-003", "US-004", "US-005"):
        project.add_backlog_item(key)
    return project


@pytest.fixture
def changes(saved: SavedProject) -> ChangeSet:
    return change_set_over(saved)


def _refused_rules(changes: ChangeSet, link: LinkEntry) -> set[RuleName]:
    before = changes.changes
    with pytest.raises(IntegrityError) as refused:
        changes.add_link(link)
    assert changes.changes == before
    return {violation.rule for violation in refused.value.violations}


def _status(changes: ChangeSet, item_id: str) -> ReviewStatus:
    return changes.entries.item(item_id_of(item_id)).review_status


# - links -


def test_a_link_is_read_before_it_is_saved(changes: ChangeSet) -> None:
    link = LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-001"))

    changes.add_link(link)

    assert changes.entries.links_from(item_id_of("ASM-001")) == [link]
    assert changes.changes == (LinkAdded(link),)


@pytest.mark.parametrize(
    ("link_type", "source", "target", "rule"),
    [
        (CONCERNS, "nowhere", "RAW-001", RuleName.LINK_ENDPOINTS),
        (CONCERNS, "ASM-001", "nowhere", RuleName.LINK_ENDPOINTS),
        (CONCERNS, "ASM-001", "of-another-project", RuleName.LINK_ENDPOINTS),
        (CONCERNS, "ASM-001", "SEC-001", RuleName.LINK_ENDPOINTS),
        (DEPENDS_ON, "US-003", "US-003", RuleName.NO_SELF_LINK),
        (CONCERNS, "RAW-001", "ASM-001", RuleName.LINK_TYPE),
        (LinkType("likes"), "ASM-001", "RAW-001", RuleName.LINK_TYPE),
        (SUPERSEDES, "ASM-001", "RAW-001", RuleName.LINK_TYPE),
    ],
)
def test_a_link_that_breaks_a_rule_is_refused(  # noqa: PLR0913, PLR0917 - one column of the table each
    saved: SavedProject,
    changes: ChangeSet,
    link_type: LinkType,
    source: str,
    target: str,
    rule: RuleName,
) -> None:
    saved.add_section("SEC-001")
    saved.add_item("of-another-project", RAW, raw_content("x"), project_id=OTHER_PROJECT)

    assert rule in _refused_rules(
        changes, LinkEntry(link_type, item_id_of(source), item_id_of(target))
    )


# The kind at the other end of the link of a quote case.
OTHER_END = {
    ("evidenced_by", "target"): RAW,
    ("evidenced_by", "source"): MESSAGE,
    ("stated_by", "target"): RAW,
    ("derived_from", "source"): ItemKind("analyzed_requirement"),
    ("concerns", "target"): ASSUMPTION,
}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_link_quotes_only_words_that_are_there(
    saved: SavedProject, changes: ChangeSet, case: QuoteCase
) -> None:
    saved.add_item("quoted", ItemKind(case.kind), case.content)
    saved.add_item("other", OTHER_END[case.link_type, case.side], {})
    quoted, other = item_id_of("quoted"), item_id_of("other")
    source, target = (quoted, other) if case.side == "source" else (other, quoted)
    quote = {"source_quote": None, "target_quote": None} | {f"{case.side}_quote": case.quote}
    link = LinkEntry(
        LinkType(case.link_type),
        source,
        target,
        source_quote=quote["source_quote"],
        target_quote=quote["target_quote"],
    )

    if case.problem is None:
        changes.add_link(link)
        assert changes.entries.links_from(link.source_id) == [link]
    else:
        assert RuleName.QUOTE in _refused_rules(changes, link)


@pytest.mark.parametrize("is_first_saved", [True, False])
def test_links_that_close_a_loop_are_refused(
    saved: SavedProject, changes: ChangeSet, *, is_first_saved: bool
) -> None:
    first = LinkEntry(DEPENDS_ON, item_id_of("US-003"), item_id_of("US-004"))
    changes.add_link(LinkEntry(DEPENDS_ON, item_id_of("US-004"), item_id_of("US-005")))
    if is_first_saved:
        saved.links.append(first)
    else:
        changes.add_link(first)

    assert _refused_rules(
        changes, LinkEntry(DEPENDS_ON, item_id_of("US-005"), item_id_of("US-003"))
    ) == {RuleName.NO_CYCLE}


def test_a_repeated_link_takes_the_place_of_the_saved_one(
    saved: SavedProject, changes: ChangeSet
) -> None:
    saved.links.append(
        LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-001"), note="old")
    )
    again = LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-001"), note="new")

    changes.add_link(again)

    assert changes.entries.links_from(item_id_of("ASM-001")) == [again]


def test_a_superseded_item_takes_no_new_link(saved: SavedProject, changes: ChangeSet) -> None:
    saved.supersede("RAW-001")
    saved.supersede("US-003")

    assert _refused_rules(
        changes, LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-001"))
    ) == {RuleName.CURRENT_ITEM}
    assert _refused_rules(
        changes, LinkEntry(DEPENDS_ON, item_id_of("US-003"), item_id_of("US-004"))
    ) == {RuleName.CURRENT_ITEM}


# - superseding -


def test_a_supersedes_link_marks_its_target(changes: ChangeSet) -> None:
    link = LinkEntry(SUPERSEDES, item_id_of("RAW-002"), item_id_of("RAW-001"))

    changes.add_link(link)

    assert _status(changes, "RAW-001") == ReviewStatus.SUPERSEDED
    assert changes.changes == (LinkAdded(link), ItemSuperseded(item_id_of("RAW-001")))


def test_a_split_and_a_merge(changes: ChangeSet) -> None:
    """Two items take the place of one, and one of them takes the place of another as well."""
    changes.add_link(LinkEntry(SUPERSEDES, item_id_of("RAW-002"), item_id_of("RAW-001")))
    changes.add_link(LinkEntry(SUPERSEDES, item_id_of("RAW-003"), item_id_of("RAW-001")))
    changes.add_link(LinkEntry(SUPERSEDES, item_id_of("RAW-003"), item_id_of("RAW-002")))

    superseded = [change for change in changes.changes if isinstance(change, ItemSuperseded)]
    assert [change.item_id for change in superseded] == [
        item_id_of("RAW-001"),
        item_id_of("RAW-002"),
    ]


def test_a_superseded_item_supersedes_nothing(saved: SavedProject, changes: ChangeSet) -> None:
    saved.supersede("RAW-002")

    assert _refused_rules(
        changes, LinkEntry(SUPERSEDES, item_id_of("RAW-002"), item_id_of("RAW-001"))
    ) == {RuleName.CURRENT_ITEM}


def test_an_item_without_a_replacement_is_deleted(changes: ChangeSet) -> None:
    raw = changes.entries.item(item_id_of("RAW-001"))

    changes.delete_item(item_id_of("RAW-001"))

    assert changes.entries.find_item(raw.id) is None
    assert raw.key not in {item.key for item in changes.entries.items_of(raw.artifact_id)}
    assert changes.changes == (ItemDeleted(raw),)


class _WorkFailedError(Exception):
    """The work around the changes failed, for a reason of its own."""


def test_the_changes_of_failed_work_are_undone_together(changes: ChangeSet) -> None:
    def drop_then_fail() -> None:
        with changes.all_or_nothing():
            changes.delete_item(item_id_of("RAW-001"))
            raise _WorkFailedError

    with pytest.raises(_WorkFailedError):
        drop_then_fail()

    assert changes.changes == ()
    assert changes.entries.find_item(item_id_of("RAW-001")) is not None


def test_the_summary_names_each_changed_item_once_by_key(changes: ChangeSet) -> None:
    changes.add_link(LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-003")))
    changes.add_link(LinkEntry(CONCERNS, item_id_of("ASM-001"), item_id_of("RAW-003"), note="a"))
    changes.add_link(LinkEntry(SUPERSEDES, item_id_of("RAW-003"), item_id_of("RAW-001")))
    changes.delete_item(item_id_of("RAW-002"))

    summary = changes.summary()

    assert (summary.added, summary.superseded, summary.deleted, summary.links_added) == (
        (),
        ("RAW-001",),
        ("RAW-002",),
        2,
    )


def test_an_epic_that_holds_stories_is_not_dropped(changes: ChangeSet) -> None:
    with pytest.raises(IntegrityError) as refused:
        changes.delete_item(item_id_of("EP-001"))

    assert {entry.rule for entry in refused.value.violations} == {RuleName.HOLDS_ITEMS}


def test_the_stories_of_an_epic_go_to_the_epic_that_takes_its_place(changes: ChangeSet) -> None:
    epic = changes.add_item(artifact_id_of(BACKLOG), STORY, backlog_content("Booking", "epic"))

    changes.add_link(LinkEntry(SUPERSEDES, epic.id, item_id_of("EP-001")))

    assert places(changes, BACKLOG, epic.id) == ["US-002"]
    assert places(changes, BACKLOG, item_id_of("EP-001")) == []


@pytest.mark.parametrize("source", ["US-002", "US-003"])
def test_a_story_does_not_take_the_place_of_an_epic_with_stories(
    changes: ChangeSet, source: str
) -> None:
    """A story holds no stories, whether it was in the epic itself or not."""
    assert _refused_rules(changes, LinkEntry(SUPERSEDES, item_id_of(source), item_id_of("EP-001")))
    assert _status(changes, "EP-001") == ReviewStatus.DRAFT
    assert changes.entries.links_from(item_id_of(source)) == []


# - an item that is written again -


def test_other_words_make_a_new_item_at_the_same_place(changes: ChangeSet) -> None:
    rewritten = changes.rewrite_item(
        item_id_of("RAW-001"), raw_content("Better"), reason=REWORK, expected_version=1
    )

    link = LinkEntry(SUPERSEDES, rewritten.id, item_id_of("RAW-001"))
    assert (rewritten.key, rewritten.position, rewritten.version) == ("RAW-101", 1, 1)
    assert rewritten.content == raw_content("Better")
    assert changes.entries.item(item_id_of("RAW-001")).content == raw_content("RAW-001")
    assert places(changes, ANALYSIS) == ["RAW-001", "RAW-101", "RAW-002", "RAW-003", "ASM-001"]
    assert changes.changes == (
        ItemAdded(rewritten),
        LinkAdded(link),
        ItemSuperseded(item_id_of("RAW-001"), expected_version=1),
    )


def test_a_status_alone_stays_on_the_item(changes: ChangeSet) -> None:
    same = changes.rewrite_item(
        item_id_of("ASM-001"), assumption_content("Payment", "confirmed"), reason=REWORK
    )

    assert (same.id, same.version) == (item_id_of("ASM-001"), 2)


def test_the_same_words_again_are_no_change(changes: ChangeSet) -> None:
    changes.rewrite_item(item_id_of("RAW-001"), raw_content("RAW-001"), reason=REWORK)

    assert changes.changes == ()


def test_a_superseded_item_is_not_written_again(saved: SavedProject, changes: ChangeSet) -> None:
    saved.supersede("RAW-001")

    with pytest.raises(IntegrityError) as refused:
        changes.rewrite_item(item_id_of("RAW-001"), raw_content("Better"), reason=REWORK)

    assert {entry.rule for entry in refused.value.violations} == {RuleName.CURRENT_ITEM}


def test_an_epic_that_is_written_again_keeps_its_stories(changes: ChangeSet) -> None:
    epic = changes.rewrite_item(
        item_id_of("EP-001"), backlog_content("Booking", "epic"), reason=REWORK
    )

    assert places(changes, BACKLOG, epic.id) == ["US-002"]


def test_a_story_is_written_again_after_its_epic_at_the_version_that_was_read(
    changes: ChangeSet,
) -> None:
    """The story moved into the new epic, which gave it a version that nobody else made."""
    epic = changes.rewrite_item(
        item_id_of("EP-001"), backlog_content("Booking", "epic"), reason=REWORK, expected_version=1
    )

    story = changes.rewrite_item(
        item_id_of("US-002"), backlog_content("Book a mentor"), reason=REWORK, expected_version=1
    )

    assert places(changes, BACKLOG, epic.id) == ["US-002", story.key]


def test_a_refused_rewrite_leaves_nothing_behind(changes: ChangeSet) -> None:
    """An epic that becomes a story cannot keep its stories: neither the new item nor the link
    stays."""
    with pytest.raises(IntegrityError):
        changes.rewrite_item(item_id_of("EP-001"), backlog_content("Booking"), reason=REWORK)

    assert changes.changes == ()
    assert _status(changes, "EP-001") == ReviewStatus.DRAFT
    assert places(changes, BACKLOG) == ["EP-001", "US-003", "US-004", "US-005"]


# - taking back an item -


def test_an_item_that_the_changes_added_is_taken_back_with_its_links(changes: ChangeSet) -> None:
    before = changes.changes
    story = changes.add_item(artifact_id_of(BACKLOG), STORY, backlog_content("Booking"))
    changes.add_link(LinkEntry(DEPENDS_ON, story.id, item_id_of("US-003")))

    assert changes.withdraw_item(story.id)

    assert changes.changes == before
    assert changes.entries.find_item(story.id) is None
    assert changes.entries.links_from(story.id) == []


def test_an_item_that_another_item_links_to_stays(changes: ChangeSet) -> None:
    story = changes.add_item(artifact_id_of(BACKLOG), STORY, backlog_content("Booking"))
    changes.add_link(LinkEntry(DEPENDS_ON, item_id_of("US-003"), story.id))
    before = changes.changes

    assert not changes.withdraw_item(story.id)

    assert changes.changes == before


def test_an_item_that_took_the_place_of_another_stays(changes: ChangeSet) -> None:
    story = changes.add_item(artifact_id_of(BACKLOG), STORY, backlog_content("Booking"))
    changes.add_link(LinkEntry(SUPERSEDES, story.id, item_id_of("US-003")))

    assert not changes.withdraw_item(story.id)


def test_a_saved_item_is_not_taken_back(changes: ChangeSet) -> None:
    assert not changes.withdraw_item(item_id_of("US-003"))


def test_a_refused_change_after_a_take_back_leaves_the_take_back(changes: ChangeSet) -> None:
    story = changes.add_item(artifact_id_of(BACKLOG), STORY, backlog_content("Booking"))
    after_add = changes.changes

    def take_back_then_break_a_rule() -> None:
        with changes.all_or_nothing():
            changes.withdraw_item(story.id)
            changes.add_link(LinkEntry(DEPENDS_ON, item_id_of("US-003"), item_id_of("US-003")))

    with pytest.raises(IntegrityError):
        take_back_then_break_a_rule()

    assert changes.changes == after_add
    assert changes.entries.find_item(story.id) is not None
