"""The tools of the workflow by name: the definition names a tool, and the registry builds it for
one step with its description."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.tools import read_tools, write_tools
from khoailanggraph.shared.files.prompt_files import fill, load_tool_description

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pydantic import BaseModel

    from khoailanggraph.modules.workflow.domain.role_execution import RoleTool
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.tools import AgentTool
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind


class UnknownToolError(LookupError):
    """The definition names a tool that the workflow does not have."""


class NoWritesError(LookupError):
    """A tool that writes was named for a step that writes nothing."""


@dataclass(frozen=True)
class StepTools:
    """What the tools of one step are built with: what they read, the limits of the agents and,
    for a step that writes, what it writes into, the kinds of draft it writes, what it hands in
    and the kinds of item that its document must hold before it may hand in."""

    scope: read_tools.ReadScope
    settings: AgentSettings
    writes: write_tools.DocumentWrites | None = None
    drafts: Sequence[write_tools.DraftKind] = ()
    submission: type[BaseModel] | None = None
    required_kinds: Sequence[ItemKind] = ()

    def document_writes(self) -> write_tools.DocumentWrites:
        """What the write tools write into. Raises `NoWritesError` for a step that writes
        nothing."""
        if self.writes is None:
            raise NoWritesError
        return self.writes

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
        }


# Builds a tool from what the step has and the words of its description.
type ToolBuilder = Callable[[StepTools, str], AgentTool]

BUILDERS: dict[str, ToolBuilder] = {
    read_tools.ENTRIES_OVERVIEW: lambda step, words: read_tools.entries_overview(step.scope, words),
    read_tools.ENTRIES_READ: lambda step, words: read_tools.entries_read(
        step.scope, words, step.settings.read_tools_max_keys
    ),
    read_tools.ENTRIES_COVERAGE: lambda step, words: read_tools.entries_coverage(step.scope, words),
    read_tools.TRANSCRIPT_READ: lambda step, words: read_tools.transcript_read(step.scope, words),
    read_tools.TRANSCRIPT_SEARCH: lambda step, words: read_tools.transcript_search(
        step.scope, words, step.settings.read_tools_max_matches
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
}


def tools_of(role_tools: Sequence[RoleTool], step: StepTools) -> list[AgentTool]:
    """The tools that a role names, in its order, each with its description."""
    tools: list[AgentTool] = []
    drafts = write_tools.drafts_by_tool(step.drafts)
    for named in role_tools:
        builder = BUILDERS.get(named.name)
        if builder is None and named.name in drafts:
            builder = _change_add(drafts[named.name])
        if builder is None:
            raise UnknownToolError(named.name)
        words = load_tool_description(GRAPH_PACKAGE, named.name)
        tools.append(builder(step, fill(words, step.description_values())))
    return tools


def _change_add(spec: write_tools.DraftKind) -> ToolBuilder:
    return lambda step, words: write_tools.change_add(
        spec, step.document_writes(), words, step.settings.write_tools_max_items
    )
