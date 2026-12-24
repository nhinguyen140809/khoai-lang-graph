"""The link rules of the domain: the pairs of kinds each link type joins, and the loops that the
acyclic link types may not close."""

from __future__ import annotations

from typing import Any

import pytest

from khoailanggraph.domain.links import has_cycle, link_pair_allowed
from khoailanggraph.modules.workflow.requirements_engineering import definition as wf
from links_cases import CYCLE_CASES, PAIR_CASES, CycleCase, PairCase
from support.params import as_params


@pytest.fixture(scope="module")
def link_types() -> dict[str, Any]:
    return wf.latest_definition().documents.link_types()


@pytest.mark.parametrize("case", as_params(PAIR_CASES))
def test_a_link_type_joins_only_the_pairs_of_the_definition(
    case: PairCase, link_types: dict[str, Any]
) -> None:
    kinds = sorted(wf.latest_definition().documents.item_kinds())

    allowed = link_pair_allowed(
        case.link_type, case.source_kind, case.target_kind, link_types, kinds
    )

    assert allowed is case.allowed


@pytest.mark.parametrize("case", as_params(CYCLE_CASES))
def test_links_of_one_type_that_come_back_to_an_item_close_a_loop(case: CycleCase) -> None:
    assert has_cycle(case.links, case.link_type) is case.loops
