"""The tools with which an agent reads the entries of the project in its step, and the scope that
every read tool reads through.

They read through the entries of the step, so they see what the step has written so far, and only
the artifact kinds that the definition lets the role read.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    item_title,
    prompt_view_chunks,
    title_chunks,
    titles_of_keys,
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
    from khoailanggraph.shared.agents.context import SectionChunk
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

# The names of the tools, as the definition names them and the model calls them.
ENTRIES_OVERVIEW = "entries_overview"
ENTRIES_LIST = "entries_list"
ENTRIES_READ = "entries_read"
ENTRIES_TRACE = "entries_trace"
ENTRIES_COVERAGE = "entries_coverage"

KEYS_NOT_FOUND = load_text(GRAPH_PACKAGE, "_keys_not_found", 1)
KEYS_NOT_SHOWN = load_text(GRAPH_PACKAGE, "_keys_not_shown", 1)
KIND_HAS_NO_ITEMS = load_text(GRAPH_PACKAGE, "_kind_has_no_items", 1)
ALL_LINKED = load_text(GRAPH_PACKAGE, "_all_linked", 1)
MORE_ITEMS = load_text(GRAPH_PACKAGE, "_more_items", 1)
NO_ITEMS_AFTER = load_text(GRAPH_PACKAGE, "_no_items_after", 1)
NO_LINKS = load_text(GRAPH_PACKAGE, "_no_links", 1)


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

    def current_items(self) -> list[ItemRecord]:
        """The current items of every artifact that the role may read."""
        return without_superseded([item for _, items in self.artifacts() for item in items])

    def titles_of(self, keys: Sequence[str]) -> list[str]:
        """What the current items of `keys` are called, in the order of the keys; a key that no
        item has is left out."""
        return titles_of_keys(self.current_items(), keys)

    def persona_titles(self, keys: Sequence[str]) -> list[str]:
        """What the personas of `keys` are called; a key that no persona has is left out."""
        personas = self.personas()
        return [item_title(personas[key]) for key in keys if key in personas]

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


class ResponseFormat(StrEnum):
    """How much of each item a read returns."""

    CONCISE = "concise"
    DETAILED = "detailed"


class _ListArgs(BaseModel):
    kind: ItemKind = Field(description="The kind of the items to list.")
    after_key: str | None = Field(
        default=None,
        description=(
            "The key of the last item that the previous call listed. Leave it out to start."
        ),
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.CONCISE,
        description=(
            "`concise` for one line per item with its key, its kind and its title, `detailed` for "
            "the whole of each item."
        ),
    )


def entries_list(scope: ReadScope, description: str, page_size: int, max_chars: int) -> AgentTool:
    """The tool that lists the current items of one kind in the order of their keys, a page at a
    time of at most `page_size` items and `max_chars` characters, cut between items; the model
    reads the next page from the key of the last item it got."""

    args = create_model(ENTRIES_LIST, __base__=_ListArgs, __doc__=description)

    @read_tool(args, recorded=True, subjects=lambda call: [layout_of(call.kind).title])
    def run(call: _ListArgs) -> str:
        of_kind = sorted(
            (item for item in scope.current_items() if item["kind"] == call.kind),
            key=lambda item: str(item["key"]),
        )
        if not of_kind:
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(KIND_HAS_NO_ITEMS, {"kind": call.kind}))
        after = call.after_key
        left = [item for item in of_kind if after is None or str(item["key"]) > after]
        if not left:
            words = {"kind": call.kind, "key": str(after)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(NO_ITEMS_AFTER, words))
        chunks = (
            prompt_view_chunks(left[:page_size])
            if call.response_format is ResponseFormat.DETAILED
            else title_chunks(left[:page_size])
        )
        shown = _whole_chunks_within(chunks, max_chars)
        page = left[: len(shown)]
        lines = "\n".join(chunk.text for chunk in shown)
        more = len(left) - len(page)
        if more <= 0:
            return lines
        words = {"count": str(more), "key": str(page[-1]["key"])}
        return "\n".join([lines, fill(MORE_ITEMS, words)])

    return run


class _KeysArgs(BaseModel):
    keys: list[str]


def entries_read(scope: ReadScope, description: str, max_keys: int, max_chars: int) -> AgentTool:
    """The tool that reads items by key, whole items within `max_chars` characters; a key without
    an item, and the keys of the items left out to keep that size, are named after the items."""
    keys_field = Annotated[
        list[str],
        Field(min_length=1, max_length=max_keys, description="The keys of the items to read."),
    ]
    args = create_model(ENTRIES_READ, __base__=_KeysArgs, __doc__=description, keys=keys_field)

    @read_tool(args, recorded=True, subjects=lambda call: scope.titles_of(call.keys))
    def run(call: _KeysArgs) -> str:
        by_key = {item["key"]: item for _, items in scope.artifacts() for item in items}
        found = [by_key[key] for key in dict.fromkeys(call.keys) if key in by_key]
        missing = [key for key in dict.fromkeys(call.keys) if key not in by_key]
        not_found = fill(KEYS_NOT_FOUND, {"keys": ", ".join(missing)})
        if not found:
            raise ToolError(ToolErrorCode.NOT_FOUND, not_found)
        chunks = prompt_view_chunks(found)
        shown = _whole_chunks_within(chunks, max_chars)
        left_out = [chunk.key for chunk in chunks[len(shown) :] if chunk.key is not None]
        notices = [
            *([fill(KEYS_NOT_SHOWN, {"keys": ", ".join(left_out)})] if left_out else []),
            *([not_found] if missing else []),
        ]
        return "\n".join([*(chunk.text for chunk in shown), *notices])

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

    @read_tool(args, recorded=True, subjects=lambda call: [layout_of(call.from_kind).title])
    def run(call: _CoverageArgs) -> str:
        current = scope.current_items()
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


class TraceDirection(StrEnum):
    """Which links of an item a trace follows: those it holds, to the items it was made from, or
    those of the items that were made from it."""

    BACKWARD = "backward"
    FORWARD = "forward"


class _TraceArgs(BaseModel):
    key: str = Field(description="The key of the item to trace, such as SR-003.")
    direction: TraceDirection = Field(
        description=(
            "`backward` for the items that this item was made from, `forward` for the items that "
            "were made from it."
        )
    )


def entries_trace(scope: ReadScope, description: str) -> AgentTool:
    """The tool that lists the links of one item, one line each with the type of the link, the
    linked item and the words that the link quotes."""

    args = create_model(ENTRIES_TRACE, __base__=_TraceArgs, __doc__=description)

    @read_tool(args, recorded=True, subjects=lambda call: scope.titles_of([call.key]))
    def run(call: _TraceArgs) -> str:
        current = {str(item["key"]): item for item in scope.current_items()}
        item = current.get(call.key)
        if item is None:
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(KEYS_NOT_FOUND, {"keys": call.key}))
        lines = (
            _backward_lines(item, current)
            if call.direction is TraceDirection.BACKWARD
            else _forward_lines(call.key, current)
        )
        return "\n".join(lines) or fill(NO_LINKS, call.model_dump(mode="json"))

    return run


def _backward_lines(item: ItemRecord, current: dict[str, ItemRecord]) -> list[str]:
    """One line for each item that the item links to."""
    return [
        _link_line(link["link_type"], current.get(target), target, link["quotes"].get(target))
        for link in item["links"]
        for target in link["targets"]
    ]


def _forward_lines(key: str, current: dict[str, ItemRecord]) -> list[str]:
    """One line for each current item that links to the item of `key`."""
    return [
        _link_line(link["link_type"], other, str(other["key"]), link["quotes"].get(key))
        for other in current.values()
        for link in other["links"]
        if key in link["targets"]
    ]


def _link_line(link_type: LinkType, linked: ItemRecord | None, key: str, quote: str | None) -> str:
    """A link as one line: its type, the key, kind and title of the linked item, and its quote."""
    named = key if linked is None else f"{key} {linked['kind']}: {item_title(linked)}"
    return f"{link_type} {named}" + ("" if quote is None else f' (quotes "{quote}")')


def _whole_chunks_within(chunks: Sequence[SectionChunk], max_chars: int) -> list[SectionChunk]:
    """The first chunks whose lines fit in `max_chars` characters, never cut inside a chunk; the
    first chunk always, so that an item longer than the limit can still be read."""
    shown: list[SectionChunk] = []
    used = 0
    for chunk in chunks:
        used += len(chunk.text) + len("\n")
        if shown and used > max_chars:
            break
        shown.append(chunk)
    return shown
