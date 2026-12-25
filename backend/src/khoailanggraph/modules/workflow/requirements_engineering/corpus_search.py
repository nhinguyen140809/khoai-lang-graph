"""The search tool of the corpus builder, and the loop in which the agent uses it.

The agent thinks of its own queries and passes them to the tool, reads what comes back and searches
again until the plan is covered by documents of different kinds. The guidance for searching well
is the description of the tool, which the model reads with the schema, the way it reads a tool
description of any other kind. The tool hands back a compact list of what was found.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from importlib import resources
from typing import TYPE_CHECKING, Any, Literal

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.workflow.application.notes import fit_note
from khoailanggraph.modules.workflow.requirements_engineering import (
    definition as workflow_definition,
)
from khoailanggraph.modules.workflow.requirements_engineering import value_lists
from khoailanggraph.modules.workflow.requirements_engineering.page_grading import (
    Voice,
    best_first,
)
from khoailanggraph.modules.workflow.requirements_engineering.search_report import report_of
from khoailanggraph.shared.agents.loop import AgentLoop, LoopLimits, LoopWords, Tool
from khoailanggraph.shared.agents.validation_issues import describe_issues
from khoailanggraph.shared.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.rules import ListedValue
    from khoailanggraph.modules.workflow.application.ports import Search
    from khoailanggraph.shared.agents.loop import Chat
    from khoailanggraph.shared.search.contract import SearchOptions
    from khoailanggraph.shared.settings import AgentSettings

# Says who speaks in the pages that a query found.
Grade = Callable[[str, "Sequence[Mapping[str, object]]"], list[Voice]]

SEARCH_TASK = load_text(__package__, "_search_task", 1)
BRIEF = load_text(__package__, "_search_brief", 1)
FOLLOW_UP = load_text(__package__, "_follow_up", 1)
REFUSED_CALL = load_text(__package__, "_refused_call", 1)
UNKNOWN_TOOL = load_text(__package__, "_unknown_tool", 1)

LOOP_WORDS = LoopWords(
    refused=lambda issues: fill(REFUSED_CALL, {"issues": describe_issues(issues)}),
    unknown_tool=lambda names: fill(UNKNOWN_TOOL, {"tools": ", ".join(names)}),
    no_calls_left=load_text(__package__, "_no_searches", 1),
)


def _source_types() -> list[ListedValue]:
    return list(
        workflow_definition.latest_definition()
        .documents.value_lists()
        .get(value_lists.SOURCE_TYPE_VALUE_LIST, [])
    )


def _search_web_schema() -> type[BaseModel]:
    """The arguments of the tool, with the kinds of document of the value list."""
    keys = tuple(str(entry["key"]) for entry in _source_types()) or (value_lists.OTHER_SOURCE_TYPE,)
    kind: Any = Literal[keys]
    return create_model(
        "SearchWeb",
        query=(
            str,
            Field(
                min_length=3,
                description=(
                    "What to search for, in your own words: an open description of the people or "
                    "the situation, without the answer that you expect."
                ),
            ),
        ),
        note=(
            str | None,
            Field(
                default=None,
                description=(
                    "One short sentence for the user, in your own words and different every "
                    'time, about what this search looks for and why, such as "Checking how '
                    'students talk about rooms that stay empty." It may join two or three '
                    "ideas. Do not repeat the query word for word, and do not start it with "
                    '"I am searching".'
                ),
            ),
        ),
        source_type=(
            kind | None,
            Field(
                default=None,
                description=(
                    "The kind of document you hope to find. It decides which sources are asked, "
                    "such as papers for a study and communities for a forum thread, and the result "
                    "is marked with it. Leave empty to ask every source."
                ),
            ),
        ),
        preferred_domains=(
            list[str],
            Field(
                default_factory=list,
                description=(
                    "Sites that you expect to hold the voices of these people, such as a student "
                    "newspaper. They are searched next to the whole web, not instead of it."
                ),
            ),
        ),
        blocked_domains=(
            list[str],
            Field(
                default_factory=list,
                description="Never return pages from these domains. Leave empty for none.",
            ),
        ),
    )


# The key of the tool in the `tools` of the definition: its title, its words and its mark.
SEARCH_TOOL = "search"

SEARCH_TOOL_DESCRIPTION = (
    (resources.files(__package__) / "tools" / "search_web.md").read_text(encoding="utf-8").strip()
)


SearchWeb = _search_web_schema()


def search_tool(limits: AgentSettings) -> type[BaseModel]:
    """`SearchWeb` with its description, as the model gets it."""
    rounds = {"max_rounds": str(limits.corpus_search_max_rounds)}
    description = fill(SEARCH_TOOL_DESCRIPTION, rounds)
    return create_model("SearchWeb", __base__=SearchWeb, __doc__=description)


def kind_lines() -> str:
    """The kinds of document the agent may look for, one line each."""
    return "\n".join(
        f"- {entry['key']}: {entry.get('description', '')}"
        for entry in _source_types()
        if entry["key"] != value_lists.OTHER_SOURCE_TYPE
    )


def task_messages(
    intent: str, plan: str, target: int, *, held: str = "", request: str = ""
) -> list[BaseMessage]:
    """The first messages of the search conversation. `held` lists the documents that the project
    has, when there are any, and `request` is what the user asked since they were found."""
    task = fill(SEARCH_TASK, {"kinds": kind_lines(), "target": str(target)})
    brief = fill(BRIEF, {"intent": intent, "plan": plan, "target": str(target)})
    if held:
        follow_up = fill(FOLLOW_UP, {"held": held, "request": request or "(nothing)"})
        brief = f"{brief}\n\n{follow_up}"
    return [SystemMessage(content=task), HumanMessage(content=brief)]


def _options_of(call: BaseModel) -> SearchOptions:
    """The options of a search that differ from the plain search."""
    given = call.model_dump(
        include={"source_type", "preferred_domains", "blocked_domains"}, exclude_defaults=True
    )
    options: SearchOptions = {}
    if kind := given.get("source_type"):
        options["route"] = kind
    if preferred := given.get("preferred_domains"):
        options["preferred_domains"] = preferred
    if blocked := given.get("blocked_domains"):
        options["blocked_domains"] = blocked
    return options


def note_of(note: str | None, query: str) -> dict[str, str]:
    """The note that tells the user what is being searched: the sentence of the agent, or, when
    it wrote none, the query on its own after a short fixed word. It is a note of the tool, so
    that the searches of a step can be shown together."""
    text = " ".join((note or "").split()) or f"Searching: {query}"
    return {"kind": "tool", "tool": SEARCH_TOOL, "text": fit_note(text)}


@dataclass
class _Found:
    """Every distinct page of a conversation by its URL, and who speaks in it when that is known."""

    pages: dict[str, dict[str, Any]] = field(default_factory=dict)
    voices: dict[str, Voice] = field(default_factory=dict)

    def best_first(self) -> list[dict[str, Any]]:
        voices = [self.voices.get(url, Voice.UNKNOWN) for url in self.pages]
        return [page for page, _ in best_first(list(self.pages.values()), voices)]


@dataclass(frozen=True)
class SearchSetup:
    """What stands behind the tool while the agent searches."""

    # Runs one search.
    search: Search
    limits: AgentSettings
    # Gets the note of each search.
    on_search: Callable[[dict[str, str]], None] | None = None
    # Says who speaks in the new pages.
    grade: Grade | None = None


def run_search_loop(
    chat: Chat, setup: SearchSetup, messages: list[BaseMessage]
) -> list[dict[str, Any]]:
    """Let the agent search until it stops, and return every distinct page it found, those in which
    the people of the study speak first.

    `chat` asks the model (bound to `SearchWeb`) for its next message. The calls and their results
    are added to `messages`.
    """
    found = _Found()
    tool = Tool(SearchWeb, partial(_run_search, setup, found))
    limits = LoopLimits(
        setup.limits.corpus_search_max_rounds, setup.limits.corpus_search_max_searches
    )
    AgentLoop(chat, [tool], limits, LOOP_WORDS).run(messages)
    return found.best_first()


def _run_search(setup: SearchSetup, found: _Found, call: BaseModel) -> str:
    """Run one call of the tool; the text for the agent."""
    query = str(call.query)  # type: ignore[attr-defined]
    if setup.on_search is not None:
        setup.on_search(note_of(call.note, query))  # type: ignore[attr-defined]
    options = _options_of(call)
    result = setup.search([query], options) if options else setup.search([query])
    fresh: list[dict[str, Any]] = []
    for hit in result.hits:
        if hit["url"] not in found.pages:
            marked: dict[str, Any] = dict(hit)
            if kind := options.get("route"):
                marked["searched_as"] = kind
            found.pages[hit["url"]] = marked
            fresh.append(marked)
    if setup.grade is None:
        return report_of(result, fresh, setup.limits)
    graded = best_first(fresh, setup.grade(query, fresh))
    found.voices.update({page["url"]: voice for page, voice in graded})
    pages, voices = [page for page, _ in graded], [voice for _, voice in graded]
    return report_of(result, pages, setup.limits, voices)


def hits_as_json_lines(hits: Sequence[Mapping[str, Any]]) -> str:
    """The pages as the curation step reads them: one JSON object per line."""
    return "\n".join(json.dumps(hit, ensure_ascii=False) for hit in hits)
