"""The tools with which an agent reads the entries and the interviews of the project in its step.

They read through the entries of the step, so they see what the step has written so far, and only
the artifact kinds that the definition lets the role read.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
    title_chunks,
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    participants_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    without_superseded,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.shared.agents.tools import AgentTool, ToolError, ToolErrorCode, read_tool
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.ids.numbered_keys import nested_number
from khoailanggraph.shared.kernel.workflow_kinds import (
    ItemKind,
    LinkType,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactRef,
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

# The names of the tools, as the definition names them and the model calls them.
ENTRIES_OVERVIEW = "entries_overview"
ENTRIES_READ = "entries_read"
ENTRIES_COVERAGE = "entries_coverage"
TRANSCRIPT_READ = "transcript_read"
TRANSCRIPT_SEARCH = "transcript_search"

KEYS_NOT_FOUND = load_text(GRAPH_PACKAGE, "_keys_not_found", 1)
PERSONA_NOT_FOUND = load_text(GRAPH_PACKAGE, "_persona_not_found", 1)
NO_MATCHES = load_text(GRAPH_PACKAGE, "_no_matches", 1)
MORE_MATCHES = load_text(GRAPH_PACKAGE, "_more_matches", 1)
KIND_HAS_NO_ITEMS = load_text(GRAPH_PACKAGE, "_kind_has_no_items", 1)
ALL_LINKED = load_text(GRAPH_PACKAGE, "_all_linked", 1)


@dataclass(frozen=True)
class ReadScope:
    """What the read tools of one step read: the entries of the step, of one project, of the
    artifact kinds that the role may read."""

    entries: EntryReader
    project_id: str
    readable: Sequence[ArtifactKind]

    def artifacts(self) -> list[tuple[ArtifactRef, list[ItemRecord]]]:
        """Every artifact that the role may read, with all of its items, in the order of the
        kinds."""
        return [
            (ref, self.entries.read_items(ref["artifact_id"]))
            for kind in self.readable
            for ref in self.entries.read_artifact_refs(self.project_id, kind)
        ]

    def interview_lines(
        self, persona: ItemRecord, keeps: Callable[[ItemRecord], bool] = lambda _: True
    ) -> list[str]:
        """The lines of the messages of the interview of a persona that `keeps` keeps, in the order
        of the interview; none before its first question."""
        record = self.entries.read_artifact(
            self.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
        )
        if record is None:
            return []
        messages = [item for item in self.entries.read_items(record["artifact_id"]) if keeps(item)]
        return transcript_lines(persona["key"], messages, participants_of(record))

    def personas(self) -> dict[str, ItemRecord]:
        """The personas of the project by key."""
        return {
            persona["key"]: persona
            for persona in orchestrator.personas_of(self.entries, self.project_id)
        }


def entries_overview(scope: ReadScope, description: str) -> AgentTool:
    """The tool that lists the artifacts and counts their current items by kind."""

    @read_tool(create_model(ENTRIES_OVERVIEW, __doc__=description), recorded=True)
    def run(_: BaseModel) -> str:
        lines = []
        for ref, items in scope.artifacts():
            counts = Counter(item["kind"] for item in without_superseded(items))
            counted = ", ".join(f"{kind}: {count}" for kind, count in sorted(counts.items()))
            lines.append(f"{ref['kind']} {ref['title']!r} v{ref['version']} ({counted})")
        return "\n".join(lines)

    return run


class _KeysArgs(BaseModel):
    keys: list[str]


def entries_read(scope: ReadScope, description: str, max_keys: int) -> AgentTool:
    """The tool that reads items by key; a key without an item is named after the items."""
    keys_field = Annotated[
        list[str],
        Field(min_length=1, max_length=max_keys, description="The keys of the items to read."),
    ]
    args = create_model(ENTRIES_READ, __base__=_KeysArgs, __doc__=description, keys=keys_field)

    @read_tool(args, recorded=True)
    def run(call: _KeysArgs) -> str:
        by_key = {item["key"]: item for _, items in scope.artifacts() for item in items}
        found = [by_key[key] for key in dict.fromkeys(call.keys) if key in by_key]
        missing = [key for key in dict.fromkeys(call.keys) if key not in by_key]
        not_found = fill(KEYS_NOT_FOUND, {"keys": ", ".join(missing)})
        if not found:
            raise ToolError(ToolErrorCode.NOT_FOUND, not_found)
        return "\n".join([prompt_views(found), *([not_found] if missing else [])])

    return run


class _CoverageArgs(BaseModel):
    from_kind: ItemKind = Field(description="The kind of the items that hold the links.")
    to_kind: ItemKind = Field(description="The kind of the items that the links point to.")
    link_type: LinkType = Field(description="The type of the links.")


def entries_coverage(scope: ReadScope, description: str) -> AgentTool:
    """The tool that lists the current items of one kind that no current item of another kind
    links to with a link type, such as the requirements that no story is derived from. The
    links of an item point from the later item to the earlier one."""
    args = create_model(ENTRIES_COVERAGE, __base__=_CoverageArgs, __doc__=description)

    @read_tool(args, recorded=True)
    def run(call: _CoverageArgs) -> str:
        current = without_superseded([item for _, items in scope.artifacts() for item in items])
        targets = [item for item in current if item["kind"] == call.to_kind]
        if not targets:
            words = {"kind": call.to_kind}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(KIND_HAS_NO_ITEMS, words))
        linked = {
            key
            for item in current
            if item["kind"] == call.from_kind
            for link in item["links"]
            if link["link_type"] == call.link_type
            for key in link["targets"]
        }
        unlinked = [item for item in targets if item["key"] not in linked]
        if not unlinked:
            return fill(ALL_LINKED, call.model_dump())
        return "\n".join(chunk.text for chunk in title_chunks(unlinked))

    return run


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
        create_model(TRANSCRIPT_READ, __base__=_InterviewArgs, __doc__=description), recorded=True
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
        create_model(TRANSCRIPT_SEARCH, __base__=_SearchArgs, __doc__=description), recorded=True
    )
    def run(call: _SearchArgs) -> str:
        personas = scope.personas()
        unknown = [key for key in call.personas if key not in personas]
        if unknown:
            words = {"persona": ", ".join(unknown), "personas": ", ".join(personas)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(PERSONA_NOT_FOUND, words))
        searched = [personas[key] for key in call.personas] or list(personas.values())
        phrase = call.query.casefold()

        def holds_phrase(message: ItemRecord) -> bool:
            return phrase in str(message["content"].get("content", "")).casefold()

        matches = [
            line for persona in searched for line in scope.interview_lines(persona, holds_phrase)
        ]
        if not matches:
            return fill(NO_MATCHES, {"query": call.query})
        shown, left_out = matches[:max_matches], len(matches) - max_matches
        more = [fill(MORE_MATCHES, {"count": str(left_out)})] if left_out > 0 else []
        return "\n".join([*shown, *more])

    return run
