"""The search tool of the corpus builder, and the loop in which the agent uses it.

The agent thinks of its own queries and passes them to the tool, reads what comes back and searches
again until the plan is covered by documents of different kinds. The guidance for searching well
is the description of the tool, which the model reads with the schema, the way it reads a tool
description of any other kind. The tool hands back a compact list of what was found.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    value_lists,
    workflow_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.research.page_grading import (
    Voice,
    best_first,
)
from khoailanggraph.modules.workflow.requirements_graph.research.search_report import (
    report_of,
)
from khoailanggraph.shared.agents.chat_messages import ChatMessage, SystemMessage, UserMessage
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.agents.tools import AgentTool, read_tool
from khoailanggraph.shared.agents.validation_issues import describe_issues
from khoailanggraph.shared.files.prompt_files import fill, load_text, load_tool_description
from khoailanggraph.shared.search.contract import SearchHit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.rules.content_rules import ListedValue
    from khoailanggraph.modules.workflow.application.ports import Search
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.middleware.narration import NoteSink
    from khoailanggraph.shared.agents.middleware.replay import CallStore
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.search.contract import SearchOptions
    from khoailanggraph.shared.types.open_types import RuntimeType

# Says who speaks in the pages that a query found.
Grade = Callable[[str, "Sequence[Mapping[str, object]]"], list[Voice]]

SEARCH_TASK = load_text(workflow_definition.GRAPH_PACKAGE, "_search_task", 1)
BRIEF = load_text(workflow_definition.GRAPH_PACKAGE, "_search_brief", 1)
FOLLOW_UP = load_text(workflow_definition.GRAPH_PACKAGE, "_follow_up", 1)
REFUSED_CALL = load_text(workflow_definition.GRAPH_PACKAGE, "_refused_call", 1)
UNKNOWN_TOOL = load_text(workflow_definition.GRAPH_PACKAGE, "_unknown_tool", 1)

LOOP_WORDS = LoopWords(
    refused=lambda issues: fill(REFUSED_CALL, {"issues": describe_issues(issues)}),
    unknown_tool=lambda names: fill(UNKNOWN_TOOL, {"tools": ", ".join(names)}),
    no_calls_left=load_text(workflow_definition.GRAPH_PACKAGE, "_no_searches", 1),
)


def _source_types() -> list[ListedValue]:
    return list(
        workflow_definition.latest_definition()
        .documents.value_lists()
        .get(value_lists.SOURCE_TYPE_VALUE_LIST, [])
    )


class SearchWebArguments(BaseModel):
    """The arguments of a call of the search tool; the kinds of document come from the value list
    of the definition when the tool is made."""

    query: str = Field(
        min_length=3,
        description=(
            "What to search for, in your own words: an open description of the people or "
            "the situation, without the answer that you expect."
        ),
    )
    source_type: ListedKey | None = Field(
        default=None,
        description=(
            "The kind of document you hope to find. It decides which sources are asked, "
            "such as papers for a study and communities for a forum thread, and the result "
            "is marked with it. Leave empty to ask every source."
        ),
    )
    preferred_domains: list[str] = Field(
        default_factory=list,
        description=(
            "Sites that you expect to hold the voices of these people, such as a student "
            "newspaper. They are searched next to the whole web, not instead of it."
        ),
    )
    blocked_domains: list[str] = Field(
        default_factory=list,
        description="Never return pages from these domains. Leave empty for none.",
    )


# The name of the tool, which the model calls and under which the `tools` of the definition give
# its title, its words and its mark.
SEARCH_TOOL = "web_search"


def _search_web_schema() -> type[SearchWebArguments]:
    """The arguments of the tool, with the kinds of document of the value list."""
    keys = tuple(str(entry["key"]) for entry in _source_types()) or (value_lists.OTHER_SOURCE_TYPE,)
    kind: RuntimeType = Literal[keys]
    source_type = SearchWebArguments.model_fields["source_type"]
    return create_model(
        SEARCH_TOOL,
        __base__=SearchWebArguments,
        source_type=(kind | None, Field(default=None, description=source_type.description)),
    )


SEARCH_TOOL_DESCRIPTION = load_tool_description(workflow_definition.GRAPH_PACKAGE, SEARCH_TOOL)


SearchWeb = _search_web_schema()


def search_tool(max_searches: int) -> type[SearchWebArguments]:
    """The search tool with its description, as the model gets it: `max_searches` is the most
    searches that the agent may make."""
    description = fill(SEARCH_TOOL_DESCRIPTION, {"max_searches": str(max_searches)})
    return create_model(SEARCH_TOOL, __base__=SearchWeb, __doc__=description)


def kind_lines() -> str:
    """The kinds of document the agent may look for, one line each."""
    return "\n".join(
        f"- {entry['key']}: {entry.get('description', '')}"
        for entry in _source_types()
        if entry["key"] != value_lists.OTHER_SOURCE_TYPE
    )


@dataclass(frozen=True)
class SearchBrief:
    """What the search is for: the product idea, the elicitation plan as JSON, the documents that
    will be kept, and the language in which the agent tells the user what it does."""

    intent: str
    plan: str
    target: int
    output_language: str


def task_messages(
    search_brief: SearchBrief, *, held: str = "", request: str = ""
) -> list[ChatMessage]:
    """The first messages of the search conversation. `held` lists the documents that the project
    has, when there are any, and `request` is what the user asked since they were found."""
    intent, plan, target = search_brief.intent, search_brief.plan, search_brief.target
    task = fill(
        SEARCH_TASK,
        {
            "kinds": kind_lines(),
            "target": str(target),
            "output_language": search_brief.output_language,
        },
    )
    brief = fill(BRIEF, {"intent": intent, "plan": plan, "target": str(target)})
    if held:
        follow_up = fill(FOLLOW_UP, {"held": held, "request": request or "(nothing)"})
        brief = f"{brief}\n\n{follow_up}"
    return [SystemMessage(task), UserMessage(brief)]


def _options_of(call: SearchWebArguments) -> SearchOptions:
    """The options of a search that differ from the plain search."""
    options: SearchOptions = {}
    if call.source_type:
        options["route"] = call.source_type
    if call.preferred_domains:
        options["preferred_domains"] = call.preferred_domains
    if call.blocked_domains:
        options["blocked_domains"] = call.blocked_domains
    return options


# The start of the id under which the agent names a page that it found, such as `H3`.
HIT_ID_PREFIX = "H"


class FoundPage(SearchHit, total=False):
    """A page that the agent found, with the id under which the agent names it, and the route of
    the search that found it when it took one."""

    hit_id: str
    searched_as: str


@dataclass
class FoundPages:
    """Every distinct page of a conversation by its URL, each with its id, and who speaks in it
    when that is known."""

    pages: dict[str, FoundPage] = field(default_factory=dict)
    voices: dict[str, Voice] = field(default_factory=dict)
    # The searches of one turn run at the same time and each adds its pages.
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def add(self, hit: SearchHit, route: str | None = None) -> FoundPage | None:
        """Keep a page found for the first time under the next id, with the route of its search,
        and return it; None for a page found before."""
        with self._lock:
            return self._add(hit, route)

    def _add(self, hit: SearchHit, route: str | None) -> FoundPage | None:
        if hit["url"] in self.pages:
            return None
        page = FoundPage(
            title=hit["title"],
            url=hit["url"],
            publisher=hit["publisher"],
            year=hit["year"],
            text=hit["text"],
            hit_id=f"{HIT_ID_PREFIX}{len(self.pages) + 1}",
        )
        if route:
            page["searched_as"] = route
        self.pages[hit["url"]] = page
        return page

    def by_id(self, hit_id: str) -> FoundPage | None:
        """The page that the agent names by `hit_id`, if one has it."""
        return next((page for page in self.pages.values() if page.get("hit_id") == hit_id), None)

    def best_first(self) -> list[SearchHit]:
        """The pages, those in which the people of the study speak first."""
        voices = [self.voices.get(url, Voice.UNKNOWN) for url in self.pages]
        return [page for page, _ in best_first(list(self.pages.values()), voices)]


@dataclass(frozen=True)
class SearchSetup:
    """What stands behind the tool while the agent searches."""

    # Runs one search.
    search: Search
    limits: AgentSettings
    # Gets what the agent says while it searches, and the query of each search.
    notes: NoteSink | None = None
    # Says who speaks in the new pages.
    grade: Grade | None = None
    # Where the step keeps the answers of the model for a rerun; None to call again.
    kept_calls: CallStore | None = None


def run_search_loop(
    client: ModelClient, setup: SearchSetup, messages: Sequence[ChatMessage]
) -> list[SearchHit]:
    """Let the agent search until it stops, and return every distinct page it found, those in which
    the people of the study speak first."""
    found = FoundPages()
    search = search_tool_of(setup, found, setup.limits.corpus_search_max_searches)
    limits = LoopLimits(
        setup.limits.corpus_search_max_rounds, setup.limits.corpus_search_max_searches
    )
    keeping = LoopKeeping(calls=setup.kept_calls, notes=setup.notes)
    AgentLoop(client, [search], limits, LOOP_WORDS, keeping=keeping).run(messages)
    return found.best_first()


def search_tool_of(setup: SearchSetup, found: FoundPages, max_searches: int) -> AgentTool:
    """The search tool of one conversation, which keeps each page that it finds in `found`;
    `max_searches` is the most searches that the agent may make."""

    @read_tool(search_tool(max_searches), parallel=True, subjects=lambda call: [call.query])
    def search(call: SearchWebArguments) -> str:
        return _run_search(setup, found, call)

    return search


def _run_search(setup: SearchSetup, found: FoundPages, call: SearchWebArguments) -> str:
    """Run one call of the tool; the text for the agent."""
    query = call.query
    options = _options_of(call)
    result = setup.search([query], options) if options else setup.search([query])
    route = options.get("route")
    fresh = [page for hit in result.hits if (page := found.add(hit, route)) is not None]
    if setup.grade is None:
        return report_of(result, fresh, setup.limits)
    graded = best_first(fresh, setup.grade(query, fresh))
    found.voices.update({page["url"]: voice for page, voice in graded})
    pages, voices = [page for page, _ in graded], [voice for _, voice in graded]
    return report_of(result, pages, setup.limits, voices)


def hits_as_json_lines(hits: Sequence[Mapping[str, object]]) -> str:
    """The pages as the curation step reads them: one JSON object per line."""
    return "\n".join(json.dumps(hit, ensure_ascii=False) for hit in hits)
