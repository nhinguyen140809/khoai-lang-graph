"""What becomes of a section of a prompt that takes more than the budget that the definition gives
it, with the words that the model reads in place of what is left out."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.domain.role_material import OverflowKind
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.shared.agents.context import (
    IndexOverflow,
    LatestOverflow,
    Overflow,
    RefuseOverflow,
    SectionChunk,
    SectionLimit,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.domain.role_material import SectionBudget

LATEST_NOTICE = load_text(GRAPH_PACKAGE, "_section_latest", 1)
INDEX_NOTICE = load_text(GRAPH_PACKAGE, "_section_index", 1)


def section_limits(budgets: Sequence[SectionBudget]) -> dict[str, SectionLimit]:
    """The limit of each section that has a budget, by the name of the section."""
    return {
        budget.section: SectionLimit(budget.budget_tokens, overflow_of(budget.overflow))
        for budget in budgets
    }


def overflow_of(kind: OverflowKind) -> Overflow:
    """The overflow of a kind, with its words."""
    match kind:
        case OverflowKind.REFUSE:
            return RefuseOverflow()
        case OverflowKind.LATEST:
            return LatestOverflow(lambda count: fill(LATEST_NOTICE, {"count": str(count)}))
        case OverflowKind.INDEX:
            return IndexOverflow(_index)


def _index(chunks: Sequence[SectionChunk]) -> str:
    """The notice, then one line for each entry: what it is called, then its key."""
    lines = [f"- {chunk.title or chunk.key} ({chunk.key})" for chunk in chunks if chunk.key]
    return "\n".join([INDEX_NOTICE, *lines])
