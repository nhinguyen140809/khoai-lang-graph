"""The descriptions of the tools that the registry builds name only the limits of the agents."""

from __future__ import annotations

from importlib import resources

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import SEARCH_TOOL
from khoailanggraph.shared.files.prompt_files import (
    PLACEHOLDER,
    TOOLS_FOLDER,
    fill,
    load_tool_description,
)
from support.run_context import AGENT_LIMITS

# The search of the corpus builder is built by its node, which fills in the calls that its loop
# allows: no setting holds that number.
_FILLED_BY_THEIR_NODE = {SEARCH_TOOL}


def _registry_tool_names() -> list[str]:
    folder = resources.files(GRAPH_PACKAGE) / "prompts" / TOOLS_FOLDER
    names = sorted(path.name.removesuffix(".md") for path in folder.iterdir())
    return [name for name in names if name not in _FILLED_BY_THEIR_NODE]


def test_every_placeholder_of_a_tool_description_is_a_limit_of_the_agents() -> None:
    unknown = {
        name: placeholder
        for name in _registry_tool_names()
        for placeholder in PLACEHOLDER.findall(load_tool_description(GRAPH_PACKAGE, name))
        if placeholder not in AgentSettings.model_fields
    }

    assert unknown == {}


def test_a_tool_description_shows_the_value_of_the_limit() -> None:
    words = fill(
        load_tool_description(GRAPH_PACKAGE, "entries_read"), AGENT_LIMITS.tool_description_values()
    )

    assert f"{AGENT_LIMITS.read_tools_max_keys}" in words
    assert PLACEHOLDER.search(words) is None
