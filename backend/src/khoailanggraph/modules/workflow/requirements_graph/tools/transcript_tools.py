"""The tools with which an agent reads the interviews of the project: one interview whole or
between two positions, and a search of every interview for a phrase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.shared.agents.tools import AgentTool, ToolError, ToolErrorCode, read_tool
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.ids.numbered_keys import nested_number
from khoailanggraph.shared.texts.keyword_ranking import holds_keywords, phrase_query

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope

# The names of the tools, as the definition names them and the model calls them.
TRANSCRIPT_READ = "transcript_read"
TRANSCRIPT_SEARCH = "transcript_search"
PERSONA_NOT_FOUND = load_text(GRAPH_PACKAGE, "_persona_not_found", 1)
NO_MATCHES = load_text(GRAPH_PACKAGE, "_no_matches", 1)
MORE_MATCHES = load_text(GRAPH_PACKAGE, "_more_matches", 1)


class _InterviewArgs(BaseModel):
    persona: str = Field(description="The key of the persona, such as PER-001.")
    first_position: int | None = Field(
        default=None, ge=1, description="The position of the first message to read."
    )
    last_position: int | None = Field(
        default=None, ge=1, description="The position of the last message to read."
    )


def transcript_read(scope: ReadScope, description: str) -> AgentTool:
    """The tool that reads the interview of one persona, or a part of it."""

    @read_tool(
        create_model(TRANSCRIPT_READ, __base__=_InterviewArgs, __doc__=description),
        recorded=True,
        subjects=lambda call: scope.persona_titles([call.persona]),
    )
    def run(call: _InterviewArgs) -> str:
        personas = scope.personas()
        persona = personas.get(call.persona)
        if persona is None:
            words = {"persona": call.persona, "personas": ", ".join(personas)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(PERSONA_NOT_FOUND, words))
        first, last = call.first_position or 0, call.last_position

        def in_range(message: ItemRecord) -> bool:
            position = nested_number(message["key"])
            return position >= first and (last is None or position <= last)

        return "\n".join(scope.interview_lines(persona, in_range))

    return run


class _SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="The phrase to find, as the people would say it.")
    personas: list[str] = Field(
        default_factory=list, description="The keys of the personas whose interviews to search."
    )


def transcript_search(scope: ReadScope, description: str, max_matches: int) -> AgentTool:
    """The tool that finds the messages of the interviews that hold a phrase."""

    @read_tool(
        create_model(TRANSCRIPT_SEARCH, __base__=_SearchArgs, __doc__=description),
        recorded=True,
        subjects=lambda call: [call.query],
    )
    def run(call: _SearchArgs) -> str:
        personas = scope.personas()
        unknown = [key for key in call.personas if key not in personas]
        if unknown:
            words = {"persona": ", ".join(unknown), "personas": ", ".join(personas)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(PERSONA_NOT_FOUND, words))
        searched = [personas[key] for key in call.personas] or list(personas.values())
        phrase = phrase_query(call.query)

        def holds_phrase(message: ItemRecord) -> bool:
            return holds_keywords(str(message["content"].get("content", "")), phrase)

        matches = [
            line for persona in searched for line in scope.interview_lines(persona, holds_phrase)
        ]
        if not matches:
            return fill(NO_MATCHES, {"query": call.query})
        shown, left_out = matches[:max_matches], len(matches) - max_matches
        more = [fill(MORE_MATCHES, {"count": str(left_out)})] if left_out > 0 else []
        return "\n".join([*shown, *more])

    return run
