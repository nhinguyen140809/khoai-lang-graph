"""The search tool of the corpus builder, and the loop in which the agent uses it.

The agent thinks of its own queries and passes them to the tool, reads what comes back and searches
again until the plan is covered by documents of different kinds. The guidance for searching well
is the description of the tool, which the model reads with the schema, the way it reads a tool
description of any other kind. The loop is plain code around the model: it runs the calls, hands
back a compact list of what was found and stops after a few rounds.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from typing import TYPE_CHECKING, Any, Literal

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field, ValidationError, create_model

from khoailanggraph.agents.requirements_engineering import definition as workflow_definition
from khoailanggraph.agents.requirements_engineering.page_grading import (
    HEARD,
    Chat,
    Voice,
    best_first,
)
from khoailanggraph.llm.note_stream import fit_note
from khoailanggraph.shared.search.contract import SearchOptions, SearchResult

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

# Searches for some queries, with the options of `SearchWeb` when there are any.
Search = Callable[..., SearchResult]
# Says who speaks in the pages that a query found.
Grade = Callable[[str, "Sequence[Mapping[str, object]]"], list[Voice]]

MAX_ROUNDS = 6
MAX_CALLS_PER_ROUND = 3
MAX_SEARCHES = 10
SNIPPET_LENGTH = 300
HITS_SHOWN_PER_SEARCH = 8

SEARCH_TASK = """\
You are collecting documents for a stakeholder study. The documents will be mined for what real
stakeholders say, do, need, fear or value, so you are looking for their voices, not for the
rules or the advertising of the organization that runs a service.

Use the tool `SearchWeb` to find them. Think of your own queries, read what comes back, and search
again with a different angle until the plan is covered. Cover each stakeholder type of the plan
and look for documents of different kinds. The kinds are:
{kinds}

Name the kind you want in `source_type`: it decides where the search looks. You do not know yet
what these people think, so ask openly, let the pages teach you the words of the field, and look
for views that do not fit the product idea as well.

When you have enough, or when more searches would find nothing new, answer with one short
sentence and no tool call. A later step chooses the documents to keep, so collect more than the
{target} that will be kept."""

BRIEF = """\
Product idea:
{intent}

Elicitation plan:
{plan}

Documents that will be kept at the end: {target}."""

FOLLOW_UP = """\


The project already has these documents:
{held}

What the user asked since:
{request}

Search only for what these documents lack for that request and for the plan, and do not look for
the same pages again. When they are enough, call no tool."""


def _source_types() -> list[dict[str, Any]]:
    return list(workflow_definition.value_lists().get("source_type", []))


def _search_web_schema() -> type[BaseModel]:
    """The tool schema, with the kinds of document taken from the value list of the definition."""
    keys = tuple(str(entry["key"]) for entry in _source_types()) or ("other",)
    kind: Any = Literal[keys]
    return create_model(
        "SearchWeb",
        __doc__=SEARCH_TOOL_DESCRIPTION,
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


def kind_lines() -> str:
    """The kinds of document the agent may look for, one line each."""
    return "\n".join(
        f"- {entry['key']}: {entry.get('description', '')}"
        for entry in _source_types()
        if entry["key"] != "other"  # noqa: PLR2004 - older than the rule
    )


def task_messages(
    intent: str, plan: str, target: int, *, held: str = "", request: str = ""
) -> list[BaseMessage]:
    """The first messages of the search conversation. `held` lists the documents that the project
    has, when there are any, and `request` is what the user asked since they were found."""
    brief = BRIEF.format(intent=intent, plan=plan, target=target)
    if held:
        brief += FOLLOW_UP.format(held=held, request=request or "(nothing)")
    return [
        SystemMessage(content=SEARCH_TASK.format(kinds=kind_lines(), target=target)),
        HumanMessage(content=brief),
    ]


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


_VOICE_WORDS = {
    Voice.FIRST_HAND: "the people speak",
    Voice.REPORTED: "reports what they say or do",
    Voice.UNKNOWN: "not clear who speaks",
    Voice.NONE: "nobody concerned speaks",
    Voice.OFF_TOPIC: "off topic",
}


def _answer_text(
    result: SearchResult, fresh: Sequence[Mapping[str, Any]], voices: Sequence[Voice] = ()
) -> str:
    """What the agent reads about one search: what is new, what did not answer, what to do next."""
    lines = [f"{len(result.hits)} pages, {len(fresh)} new."]
    if len(fresh) > HITS_SHOWN_PER_SEARCH:
        lines[0] += f" The first {HITS_SHOWN_PER_SEARCH} are shown; all of them are kept."
    if result.failed:
        lines.append(
            f"These sources did not answer: {', '.join(result.failed)}. That does not mean that "
            "they have nothing on the topic."
        )
    if not result.hits:
        lines.append("Try other words, or another kind of document.")
    elif not fresh:
        lines.append("You have seen all of them. Try another angle or another kind of document.")
    elif voices and not HEARD.intersection(voices):
        lines.append(
            "None of them lets the people speak. Try the words that they would use, another kind "
            "of document, or a neighboring group or field."
        )
    marks = [f" | {_VOICE_WORDS[voice]}" for voice in voices] or [""] * len(fresh)
    shown = list(zip(fresh, marks, strict=True))[:HITS_SHOWN_PER_SEARCH]
    for index, (hit, mark) in enumerate(shown, start=1):
        text = " ".join(str(hit["text"]).split())[:SNIPPET_LENGTH]
        lines.append(
            f"[{index}] {hit['title']} | {hit['publisher']} | {hit['url']}{mark}\n    {text}"
        )
    return "\n".join(lines)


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


def run_search_loop(
    chat: Chat,
    search: Search,
    messages: list[BaseMessage],
    on_search: Callable[[dict[str, str]], None] | None = None,
    grade: Grade | None = None,
) -> list[dict[str, Any]]:
    """Let the agent search until it stops, and return every distinct page it found, those in which
    the people of the study speak first.

    `chat` asks the model (bound to `SearchWeb`) for its next message, `search` runs one search and
    `grade` says who speaks in the new pages. A call that breaks the schema is answered with the
    error so that the agent can correct it. The loop ends when the agent calls no tool, after
    `MAX_ROUNDS` rounds or `MAX_SEARCHES` searches.
    """
    found = _Found()
    searches = 0
    for _round in range(MAX_ROUNDS):
        reply = chat(messages)
        calls = [call for call in reply.tool_calls if call["name"] == "SearchWeb"]  # noqa: PLR2004 - older than the rule
        if not calls:
            break
        messages.append(reply)
        for call in calls:
            if searches >= MAX_SEARCHES:
                text = "No more searches: collect what you have and answer."
            else:
                text, searched = _answer_call(call, search, found, on_search, grade)
                searches += searched
            messages.append(ToolMessage(content=text, tool_call_id=call["id"]))
        for call in reply.tool_calls:
            if call["name"] != "SearchWeb":  # noqa: PLR2004 - older than the rule
                messages.append(  # noqa: PERF401 - older than the rule
                    ToolMessage(content="Unknown tool. Use SearchWeb.", tool_call_id=call["id"])
                )
        if searches >= MAX_SEARCHES:
            break
    return found.best_first()


def _answer_call(
    call: Mapping[str, Any],
    search: Search,
    found: _Found,
    on_search: Callable[[dict[str, str]], None] | None,
    grade: Grade | None,
) -> tuple[str, bool]:
    """Run one call of the tool; the text for the agent, and whether a search was made."""
    try:
        parsed = SearchWeb.model_validate(call["args"])
    except ValidationError as exc:
        return f"The call was refused: {exc.errors()[0]['msg']}. Correct it and call again.", False
    query = str(parsed.query)  # type: ignore[attr-defined]
    if on_search is not None:
        on_search(note_of(parsed.note, query))  # type: ignore[attr-defined]
    options = _options_of(parsed)
    result = search([query], options) if options else search([query])
    fresh: list[dict[str, Any]] = []
    for hit in result.hits:
        if hit["url"] not in found.pages:
            marked: dict[str, Any] = dict(hit)
            if kind := options.get("route"):
                marked["searched_as"] = kind
            found.pages[hit["url"]] = marked
            fresh.append(marked)
    if grade is None:
        return _answer_text(result, fresh), True
    graded = best_first(fresh, grade(query, fresh))
    found.voices.update({page["url"]: voice for page, voice in graded})
    return _answer_text(result, [page for page, _ in graded], [voice for _, voice in graded]), True


def hits_as_json_lines(hits: Sequence[Mapping[str, Any]]) -> str:
    """The pages as the curation step reads them: one JSON object per line."""
    return "\n".join(json.dumps(hit, ensure_ascii=False) for hit in hits)
