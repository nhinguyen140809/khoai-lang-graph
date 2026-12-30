"""The tool with which an agent finds the items of the project by their words, the best match
first. It reads the items through the entries of the step, so it finds what the step has written
so far, and only the item kinds of the artifacts that the role may read."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.artifacts.domain.item_search import ItemText, searchable_fields_of
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    item_title,
    prompt_view,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import (
    ResponseFormat,
    whole_chunks_within,
)
from khoailanggraph.shared.agents.context import SectionChunk
from khoailanggraph.shared.agents.tools import AgentTool, ToolError, ToolErrorCode, read_tool
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind
from khoailanggraph.shared.texts.keyword_ranking import (
    RankedText,
    parse_keyword_query,
    rank_by_keywords,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope

# The name of the tool, as the definition names it and the model calls it.
ENTRIES_SEARCH = "entries_search"
KINDS_NOT_READABLE = load_text(GRAPH_PACKAGE, "_kinds_not_readable", 1)
NO_ITEM_MATCHES = load_text(GRAPH_PACKAGE, "_no_item_matches", 1)
MORE_ITEM_MATCHES = load_text(GRAPH_PACKAGE, "_more_item_matches", 1)


class _SearchArgs(BaseModel):
    query: str = Field(
        min_length=1,
        description=(
            'The words to find, such as `study room` or `"study room" -cancel`: a phrase in '
            "double quotes matches word after word, and a word after `-` must not be in the item."
        ),
    )
    kinds: list[ItemKind] = Field(
        default_factory=list,
        description="The kinds of item to search in. Leave it empty to search every kind you read.",
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.CONCISE,
        description=(
            "`concise` for one line per item with its key, its kind, its title and the words "
            "around the match, `detailed` for the whole of each item."
        ),
    )


def entries_search(
    scope: ReadScope, description: str, max_matches: int, max_chars: int, max_excerpt_chars: int
) -> AgentTool:
    """The tool that finds the current items that hold every word of a query, ranked, at most
    `max_matches` items within `max_chars` characters, cut between items; the model is told how
    many more match."""

    args = create_model(ENTRIES_SEARCH, __base__=_SearchArgs, __doc__=description)

    @read_tool(args, recorded=True, subjects=lambda call: [call.query])
    def run(call: _SearchArgs) -> str:
        readable = scope.readable_item_kinds()
        unknown = [kind for kind in call.kinds if kind not in readable]
        if unknown:
            words = {"kinds": ", ".join(unknown), "readable": ", ".join(readable)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(KINDS_NOT_READABLE, words))
        searched = [
            item for item in scope.current_items() if not call.kinds or item["kind"] in call.kinds
        ]
        ranked = rank_by_keywords(
            [_text_of(position, item) for position, item in enumerate(searched)],
            parse_keyword_query(call.query),
            max_excerpt_chars=max_excerpt_chars,
        )
        if not ranked:
            return fill(NO_ITEM_MATCHES, {"query": call.query})
        chunks = [
            _match_chunk(searched[int(match.text_id)], match, call.response_format)
            for match in ranked[:max_matches]
        ]
        shown = whole_chunks_within(chunks, max_chars)
        lines = [chunk.text for chunk in shown]
        left_out = len(ranked) - len(shown)
        if left_out > 0:
            lines.append(fill(MORE_ITEM_MATCHES, {"count": str(left_out)}))
        return "\n".join(lines)

    return run


def _text_of(position: int, item: ItemRecord) -> ItemText:
    """What the search reads of an item, named by its position in the searched list, since an
    item that the step has not saved yet has no id of the database."""
    return ItemText(str(position), searchable_fields_of(item["kind"], item["key"], item["content"]))


def _match_chunk(
    item: ItemRecord, match: RankedText, response_format: ResponseFormat
) -> SectionChunk:
    if response_format is ResponseFormat.DETAILED:
        view = prompt_view(item) | {
            "matched_field": match.matched_field,
            "match_excerpt": match.match_excerpt,
        }
        text = json.dumps(view, ensure_ascii=False)
    else:
        text = (
            f"{item['key']} {item['kind']}: {item_title(item)}"
            f" | {match.matched_field}: {match.match_excerpt}"
        )
    return SectionChunk(text, item["key"], item_title(item))
