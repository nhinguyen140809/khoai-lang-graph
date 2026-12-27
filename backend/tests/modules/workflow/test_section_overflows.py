"""What the model of a role reads in place of a section that is too long."""

from __future__ import annotations

import pytest

from khoailanggraph.modules.workflow.domain.role_material import OverflowKind, SectionBudget
from khoailanggraph.modules.workflow.requirements_graph.context.section_overflows import (
    INDEX_NOTICE,
    overflow_of,
    section_limits,
)
from khoailanggraph.shared.agents.context import (
    IndexOverflow,
    LatestOverflow,
    RefuseOverflow,
    SectionChunk,
)
from khoailanggraph.shared.agents.tokens import TokenEstimator

ONE_TO_ONE = TokenEstimator(1)


def test_an_index_lists_the_title_then_the_key_of_each_entry() -> None:
    chunks = [SectionChunk("{...}", "PER-001", "Lan, tenant"), SectionChunk("{...}", "PER-002")]

    fitted = overflow_of(OverflowKind.INDEX).fit(chunks, 1_000, ONE_TO_ONE)

    assert fitted is not None
    assert fitted.text.splitlines() == [
        *INDEX_NOTICE.splitlines(),
        "- Lan, tenant (PER-001)",
        "- PER-002 (PER-002)",
    ]


def test_the_latest_entries_say_how_many_earlier_ones_are_left_out() -> None:
    chunks = [SectionChunk("one"), SectionChunk("two"), SectionChunk("three")]

    fitted = overflow_of(OverflowKind.LATEST).fit(chunks, 45, ONE_TO_ONE)

    assert fitted is not None
    assert fitted.text.endswith("2 earlier entries are left out here.\nthree")


@pytest.mark.parametrize(
    ("kind", "overflow"),
    [
        (OverflowKind.REFUSE, RefuseOverflow),
        (OverflowKind.LATEST, LatestOverflow),
        (OverflowKind.INDEX, IndexOverflow),
    ],
)
def test_each_kind_has_its_overflow(kind: OverflowKind, overflow: type) -> None:
    assert isinstance(overflow_of(kind), overflow)


def test_the_limits_are_by_section() -> None:
    limits = section_limits([SectionBudget("personas", 9_400, OverflowKind.INDEX)])

    assert list(limits) == ["personas"]
    assert limits["personas"].budget_tokens == 9_400


def test_a_budget_of_the_definition_is_above_zero() -> None:
    with pytest.raises(ValueError, match="'personas' is above 0"):
        SectionBudget("personas", 0, OverflowKind.INDEX)
