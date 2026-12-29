"""The tools of the workflow by name: the definition names a tool, and the registry builds it for
one step with its description."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.tools import (
    decision_tools,
    draft_kinds,
    read_tools,
    source_tools,
    transcript_tools,
    write_tools,
)
from khoailanggraph.shared.files.prompt_files import fill, load_tool_description

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from pydantic import BaseModel

    from khoailanggraph.modules.workflow.domain.role_execution import RoleTool
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope
    from khoailanggraph.shared.agents.tools import AgentTool
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind


class UnknownToolError(LookupError):
    """The definition names a tool that the workflow does not have."""


class NoWritesError(LookupError):
    """A tool that writes was named for a step that writes nothing."""


class NoUserAsksError(LookupError):
    """A tool of the decisions of the user was named for a step that cannot reach them."""


class NoReadScopeError(LookupError):
    """A tool that reads the documents was named for a step that reads none."""


@dataclass(frozen=True)
class StepTools:
    """What the tools of one step are built with: what they read, the limits of the agents and,
    for a step that writes, what it writes into, the kinds of draft it writes, what it hands in
    and the kinds of item that its document must hold before it may hand in, for a step of an
    agent node, how it reads the decisions of the user and asks, and the tools that the step
    builds itself, by name. A loop that reads no document, such as one measured outside a run, has
    no read scope."""

    scope: ReadScope | None
    settings: AgentSettings
    writes: write_tools.DocumentWrites | None = None
    drafts: Sequence[draft_kinds.DraftKind] = ()
    submission: type[BaseModel] | None = None
    required_kinds: Sequence[ItemKind] = ()
    asks: decision_tools.UserAsks | None = None
    # The tools that stand on what only the step has, such as the search of the corpus builder.
    own_tools: Mapping[str, AgentTool] = field(default_factory=dict)

    def read_scope(self) -> ReadScope:
        """What the read tools read. Raises `NoReadScopeError` for a step that reads nothing."""
        if self.scope is None:
            raise NoReadScopeError
        return self.scope

    def document_writes(self) -> write_tools.DocumentWrites:
        """What the write tools write into. Raises `NoWritesError` for a step that writes
        nothing."""
        if self.writes is None:
            raise NoWritesError
        return self.writes

    def user_asks(self) -> decision_tools.UserAsks:
        """How the step reads the decisions of the user and asks. Raises `NoUserAsksError` for a
        step that was given none."""
        if self.asks is None:
            raise NoUserAsksError
        return self.asks

    def hand_in(self) -> type[BaseModel]:
        """What the agent hands in. Raises `NoWritesError` for a step that hands in nothing."""
        if self.submission is None:
            raise NoWritesError
        return self.submission

    def description_values(self) -> dict[str, str]:
        """The values of the placeholders of the descriptions."""
        return {
            "max_keys": str(self.settings.read_tools_max_keys),
            "max_matches": str(self.settings.read_tools_max_matches),
            "max_items": str(self.settings.write_tools_max_items),
            "max_chars": str(self.settings.read_tools_max_chars),
        }


# Builds a tool from what the step has and the words of its description.
type ToolBuilder = Callable[[StepTools, str], AgentTool]

BUILDERS: dict[str, ToolBuilder] = {
    read_tools.ENTRIES_OVERVIEW: lambda step, words: read_tools.entries_overview(
        step.read_scope(), words
    ),
    read_tools.ENTRIES_LIST: lambda step, words: read_tools.entries_list(
        step.read_scope(),
        words,
        step.settings.read_tools_max_keys,
        step.settings.read_tools_max_chars,
    ),
    read_tools.ENTRIES_READ: lambda step, words: read_tools.entries_read(
        step.read_scope(),
        words,
        step.settings.read_tools_max_keys,
        step.settings.read_tools_max_chars,
    ),
    read_tools.ENTRIES_TRACE: lambda step, words: read_tools.entries_trace(
        step.read_scope(), words
    ),
    read_tools.ENTRIES_COVERAGE: lambda step, words: read_tools.entries_coverage(
        step.read_scope(), words
    ),
    transcript_tools.TRANSCRIPT_READ: lambda step, words: transcript_tools.transcript_read(
        step.read_scope(), words
    ),
    transcript_tools.TRANSCRIPT_SEARCH: lambda step, words: transcript_tools.transcript_search(
        step.read_scope(), words, step.settings.read_tools_max_matches
    ),
    source_tools.SOURCES_READ: lambda step, words: source_tools.sources_read(
        step.read_scope(), words, step.settings.read_tools_max_chars
    ),
    source_tools.SOURCES_FIND_QUOTE: lambda step, words: source_tools.sources_find_quote(
        step.read_scope(), words
    ),
    write_tools.CHANGE_SUPERSEDE: lambda step, words: write_tools.change_supersede(
        step.document_writes(), words
    ),
    write_tools.CHANGE_REVIEW: lambda step, words: write_tools.change_review(
        step.document_writes(), words
    ),
    write_tools.STEP_SUBMIT: lambda step, words: write_tools.step_submit(
        step.hand_in(), words, step.writes, step.required_kinds
    ),
    decision_tools.DECISIONS_OVERVIEW: lambda step, words: decision_tools.decisions_overview(
        step.user_asks(), words
    ),
    decision_tools.DECISIONS_READ: lambda step, words: decision_tools.decisions_read(
        step.user_asks(), words, step.settings.read_tools_max_keys
    ),
    decision_tools.ASK_USER: lambda step, words: decision_tools.ask_user(step.user_asks(), words),
}


def tools_of(role_tools: Sequence[RoleTool], step: StepTools) -> list[AgentTool]:
    """The tools that a role names, in its order, each with its description."""
    tools: list[AgentTool] = []
    drafts = draft_kinds.drafts_by_tool(step.drafts)
    for named in role_tools:
        own = step.own_tools.get(named.name)
        if own is not None:
            tools.append(own)
            continue
        builder = BUILDERS.get(named.name)
        if builder is None and named.name in drafts:
            builder = _change_add(drafts[named.name])
        if builder is None:
            raise UnknownToolError(named.name)
        words = load_tool_description(GRAPH_PACKAGE, named.name)
        tools.append(builder(step, fill(words, step.description_values())))
    return tools


def _change_add(spec: draft_kinds.DraftKind) -> ToolBuilder:
    return lambda step, words: write_tools.change_add(
        spec, step.document_writes(), words, step.settings.write_tools_max_items
    )
