"""The sections of the prompt of the requirement engineer that come from the analysis: what it
writes the specification from."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import LatentNeedContent
from khoailanggraph.modules.artifacts.domain.content.items.latent_need import LatentNeedDisposition
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import prompt_views
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.shared.agents.context import EMPTY_INPUT

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord


def analysis_sections(analysis_items: list[ItemRecord]) -> dict[str, str]:
    """The live items of the analysis, by the section that reads them; a section with none says so.
    Only the analysis that is still open goes back to the engineer: the latent needs that nobody
    turned down, and the conflicts and questions that nobody answered."""
    return {
        "analyzed_requirements": prompt_views(analysis_items) or EMPTY_INPUT,
        "latent_needs": prompt_views(
            [
                entry
                for entry in analysis_items
                if entry["kind"] == kinds.LATENT_NEED
                and content_of(entry, LatentNeedContent).disposition is LatentNeedDisposition.OPEN
            ]
        )
        or EMPTY_INPUT,
        "assumptions": prompt_views(
            [entry for entry in analysis_items if entry["kind"] == kinds.ASSUMPTION]
        )
        or EMPTY_INPUT,
        "conflicts": prompt_views(
            [
                entry
                for entry in analysis_items
                if is_open_question(entry, of_kinds=frozenset({kinds.CONFLICT}))
            ]
        )
        or EMPTY_INPUT,
        "open_questions": prompt_views(
            [entry for entry in analysis_items if is_open_question(entry)]
        )
        or EMPTY_INPUT,
    }
