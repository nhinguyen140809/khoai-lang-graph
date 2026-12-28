"""How the corpus builder keeps a page with a tool: it names the page by the id that the search or
the list of uploads gave it, and the step copies the page into the corpus. The model never types
an address, so the corpus holds only pages that were found."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.corpus_outputs import (
    SelectedSource,
    SourceSelection,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import (
    SOURCE_EXCERPT_LENGTH,
    origin_of,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import DraftKind
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Set as AbstractSet

    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import (
        FoundPages,
    )

# The tool that keeps pages as documents of the corpus.
SOURCES_SELECT = "sources_select"
# What the model reads when no page has the id that it names, and when the corpus has the page.
HIT_NOT_FOUND = load_text(GRAPH_PACKAGE, "_hit_not_found", 1)
HIT_ALREADY_KEPT = load_text(GRAPH_PACKAGE, "_hit_already_kept", 1)
# The fields of a selection that the document of the corpus does not hold.
_CHOICE_FIELDS = frozenset({"ref", "supersedes", "hit_id"})


def source_selection_kind(found: FoundPages, held_urls: AbstractSet[str]) -> DraftKind:
    """The documents of the corpus as the tool writes them: each the page of `found` that the
    selection names, refused when no page has its id or when the corpus already holds the page,
    whose address is in `held_urls` or was kept earlier in the step."""
    kept = set(held_urls)

    def prepared(draft: ItemDraft) -> ItemDraft:
        selection = _selection(draft)
        page = found.by_id(selection.hit_id)
        words = {"hit_id": selection.hit_id}
        if page is None:
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(HIT_NOT_FOUND, words))
        if page["url"] in kept:
            raise ToolError(ToolErrorCode.RULE_VIOLATION, fill(HIT_ALREADY_KEPT, words))
        text = page["text"] or ""
        return SelectedSource(
            **selection.model_dump(),
            title=page["title"] or page["url"],
            url=page["url"],
            publisher=page["publisher"],
            year=page["year"] or "",
            excerpt=text[:SOURCE_EXCERPT_LENGTH],
            text=text,
            origin=origin_of(page["url"]),
        )

    def content(draft: ItemDraft) -> dict[str, object]:
        source = _selected(draft)
        kept.add(source.url)
        return source.model_dump(mode="json", exclude=set(_CHOICE_FIELDS))

    return DraftKind(
        kinds.SOURCE_DOCUMENT,
        SourceSelection,
        {},
        preparation=prepared,
        item_content=content,
        named_tool=SOURCES_SELECT,
        counted=False,
    )


def _selection(draft: ItemDraft) -> SourceSelection:
    if not isinstance(draft, SourceSelection):
        msg = f"a page of the corpus was chosen as {type(draft).__name__}"
        raise TypeError(msg)
    return draft


def _selected(draft: ItemDraft) -> SelectedSource:
    if not isinstance(draft, SelectedSource):
        msg = f"a page of the corpus was written as {type(draft).__name__}"
        raise TypeError(msg)
    return draft
