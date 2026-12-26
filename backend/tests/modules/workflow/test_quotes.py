"""The quote rules of a link, and what an agent's quote becomes when it breaks them."""

from __future__ import annotations

import pytest

from khoailanggraph.modules.artifacts.domain.rules import link_rules
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls import links
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    ItemLink,
    MessageLink,
)
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
from support.quote_cases import CASES, QuoteCase


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_a_quote_holds_or_breaks_a_rule(case: QuoteCase) -> None:
    link_type = LinkType(case.link_type)
    violations = link_rules.check_quote(
        case.side,
        case.quote,
        link_type=link_type,
        link_type_rules=wf.latest_definition().documents.link_types()[link_type],
        kind=ItemKind(case.kind),
        content=case.content,
    )

    if case.problem is None:
        assert violations == []
    else:
        assert [case.problem in violation.message for violation in violations] == [True]


def test_an_agent_names_a_link_by_a_key_or_an_object() -> None:
    by_key = "R1"
    by_object = ItemLink(item="R2", source_quote="a", target_quote="b")
    by_message = MessageLink(message="M1", target_quote="c")

    assert [links.key_of(ref) for ref in (by_key, by_object, by_message)] == ["R1", "R2", "M1"]
    assert [links._quotes_of(ref) for ref in (by_key, by_object, by_message)] == [  # noqa: SLF001 - older than the rule
        (None, None),
        ("a", "b"),
        (None, "c"),
    ]
