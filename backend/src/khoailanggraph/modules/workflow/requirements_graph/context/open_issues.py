"""Which questions of the analysis are still open: the ambiguities and the conflicts that no one
has resolved or dismissed yet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.issues import IssueStatus
from khoailanggraph.modules.artifacts.domain.content.items import (
    AmbiguityIssueContent,
    ConflictContent,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

# The content model of each kind of question that the analysis raises.
_QUESTION_MODELS: dict[ItemKind, type[AmbiguityIssueContent | ConflictContent]] = {
    kinds.AMBIGUITY_ISSUE: AmbiguityIssueContent,
    kinds.CONFLICT: ConflictContent,
}


def is_open_question(entry: ItemRecord, *, of_kinds: frozenset[ItemKind] | None = None) -> bool:
    """Whether `entry` is an ambiguity or a conflict that is still open; `of_kinds` keeps only
    the questions of those kinds."""
    model = _QUESTION_MODELS.get(entry["kind"])
    if model is None or (of_kinds is not None and entry["kind"] not in of_kinds):
        return False
    return content_of(entry, model).status is IssueStatus.OPEN
