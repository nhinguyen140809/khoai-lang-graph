"""The tools of the workflow by name: the definition names a tool, and the registry builds it for
one step with its description."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.tools import read_tools
from khoailanggraph.shared.files.prompt_files import fill, load_tool_description

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.workflow.domain.role_execution import RoleTool
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.tools import AgentTool


class UnknownToolError(LookupError):
    """The definition names a tool that the workflow does not have."""


@dataclass(frozen=True)
class StepTools:
    """What the tools of one step are built with: what they read, and the limits of the agents."""

    scope: read_tools.ReadScope
    settings: AgentSettings

    def description_values(self) -> dict[str, str]:
        """The values of the placeholders of the descriptions."""
        return {
            "max_keys": str(self.settings.read_tools_max_keys),
            "max_matches": str(self.settings.read_tools_max_matches),
        }


# Builds a tool from what the step has and the words of its description.
type ToolBuilder = Callable[[StepTools, str], AgentTool]

BUILDERS: dict[str, ToolBuilder] = {
    read_tools.ENTRIES_OVERVIEW: lambda step, words: read_tools.entries_overview(step.scope, words),
    read_tools.ENTRIES_READ: lambda step, words: read_tools.entries_read(
        step.scope, words, step.settings.read_tools_max_keys
    ),
    read_tools.TRANSCRIPT_READ: lambda step, words: read_tools.transcript_read(step.scope, words),
    read_tools.TRANSCRIPT_SEARCH: lambda step, words: read_tools.transcript_search(
        step.scope, words, step.settings.read_tools_max_matches
    ),
}


def tools_of(role_tools: Sequence[RoleTool], step: StepTools) -> list[AgentTool]:
    """The tools that a role names, in its order, each with its description."""
    tools: list[AgentTool] = []
    for named in role_tools:
        builder = BUILDERS.get(named.name)
        if builder is None:
            raise UnknownToolError(named.name)
        words = load_tool_description(GRAPH_PACKAGE, named.name)
        tools.append(builder(step, fill(words, step.description_values())))
    return tools
