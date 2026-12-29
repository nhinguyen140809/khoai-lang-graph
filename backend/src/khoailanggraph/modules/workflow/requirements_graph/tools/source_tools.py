"""The tools with which an agent reads the research documents of the project, a page at a time,
and checks that some words are in a document word for word.

What a document says comes from outside the project, so it reaches the model as a JSON object
with the key of its document, never as words of the prompt.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.artifacts.domain.content.items import SourceDocumentContent
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.shared.agents.tools import AgentTool, ToolError, ToolErrorCode, read_tool
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.texts.plain_text import find_words, nearest_sentence, page_of

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import ReadScope

# The names of the tools, as the definition names them and the model calls them.
SOURCES_READ = "sources_read"
SOURCES_FIND_QUOTE = "sources_find_quote"

SOURCE_NOT_FOUND = load_text(GRAPH_PACKAGE, "_source_not_found", 1)
TEXT_ENDED = load_text(GRAPH_PACKAGE, "_text_ended", 1)


def source_text(scope: ReadScope, key: str) -> str:
    """The text of the research document of `key`. Raises a `ToolError` that names the documents
    there are when no document has the key."""
    documents = {
        str(item["key"]): item
        for item in scope.current_items()
        if item["kind"] == kinds.SOURCE_DOCUMENT
    }
    document = documents.get(key)
    if document is None:
        words = {"key": key, "keys": ", ".join(sorted(documents)) or "-"}
        raise ToolError(ToolErrorCode.NOT_FOUND, fill(SOURCE_NOT_FOUND, words))
    return content_of(document, SourceDocumentContent).text


class _SourceReadArgs(BaseModel):
    key: str = Field(description="The key of the document, such as SRC-001.")
    first_char: int = Field(
        default=0,
        ge=0,
        description="The position of the first character to read: 0 for the start, or the "
        "`next_char` of the page read before.",
    )


def sources_read(scope: ReadScope, description: str, max_chars: int) -> AgentTool:
    """The tool that reads one page of a research document, from a position of its text."""

    args = create_model(SOURCES_READ, __base__=_SourceReadArgs, __doc__=description)

    @read_tool(args, recorded=True, subjects=lambda call: scope.titles_of([call.key]))
    def run(call: _SourceReadArgs) -> str:
        text = source_text(scope, call.key)
        if call.first_char >= len(text):
            words = {"key": call.key, "length": str(len(text))}
            raise ToolError(ToolErrorCode.INVALID_ARGUMENT, fill(TEXT_ENDED, words))
        part = page_of(text, call.first_char, max_chars)
        next_char = call.first_char + len(part)
        page = {
            "source": call.key,
            "first_char": call.first_char,
            "next_char": next_char if next_char < len(text) else None,
            "length": len(text),
            "content": part,
        }
        return json.dumps(page, ensure_ascii=False)

    return run


class _QuoteArgs(BaseModel):
    key: str = Field(description="The key of the document, such as SRC-001.")
    quote: str = Field(min_length=1, description="The words to find, as you would copy them.")


def sources_find_quote(scope: ReadScope, description: str) -> AgentTool:
    """The tool that says whether some words are in a research document one after another, as
    the document writes them, or else which sentence of the document is most like them."""

    args = create_model(SOURCES_FIND_QUOTE, __base__=_QuoteArgs, __doc__=description)

    @read_tool(args, recorded=True, subjects=lambda call: [call.quote])
    def run(call: _QuoteArgs) -> str:
        text = source_text(scope, call.key)
        found = find_words(text, call.quote)
        if found is not None:
            return json.dumps(
                {"source": call.key, "verbatim": True, "quote": found}, ensure_ascii=False
            )
        nearest = nearest_sentence(text, call.quote)
        return json.dumps(
            {"source": call.key, "verbatim": False, "nearest": nearest}, ensure_ascii=False
        )

    return run
