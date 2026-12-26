"""The link rules of the domain: the pairs of kinds each link type joins, and the loops that the
acyclic link types may not close."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.kinds.links import has_cycle, link_pair_allowed
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
from support.links_cases import CYCLE_CASES, PAIR_CASES, CycleCase, PairCase
from support.named_ids import item_id_of
from support.params import as_params

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        LinkTypeDefinition,
    )


@pytest.fixture(scope="module")
def link_types() -> dict[LinkType, LinkTypeDefinition]:
    return wf.latest_definition().documents.link_types()


@pytest.mark.parametrize("case", as_params(PAIR_CASES))
def test_a_link_type_joins_only_the_pairs_of_the_definition(
    case: PairCase, link_types: dict[LinkType, LinkTypeDefinition]
) -> None:
    kinds = sorted(wf.latest_definition().documents.item_kinds())

    allowed = link_pair_allowed(
        LinkType(case.link_type),
        ItemKind(case.source_kind),
        ItemKind(case.target_kind),
        link_types,
        kinds,
    )

    assert allowed is case.allowed


@pytest.mark.parametrize("case", as_params(CYCLE_CASES))
def test_links_of_one_type_that_come_back_to_an_item_close_a_loop(case: CycleCase) -> None:
    links = [
        (item_id_of(source), item_id_of(target), LinkType(link_type))
        for source, target, link_type in case.links
    ]

    assert has_cycle(links, LinkType(case.link_type)) is case.loops
