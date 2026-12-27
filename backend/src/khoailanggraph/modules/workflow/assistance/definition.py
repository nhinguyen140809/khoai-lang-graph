"""The definition of the assistance workflow, read from its published file.

`definition.v1.json` is a copy of `docs/workflow/assistance.v1.json`; run
`scripts/sync_from_docs.py` after a change there. It names the one agent that answers a message
about the app, the tools it may read with, and the number of reads it may make for one message.
The model-facing words of each tool live beside the code of the tool, as the words of a prompt do.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.definition.role_conversations import role_conversation_of
from khoailanggraph.shared.files.package_files import package_file_bytes
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.domain.role_conversation import RoleConversation
    from khoailanggraph.shared.types.open_types import JsonDocument

# The package of the assistance, whose folders hold its definition and its prompts.
GRAPH_PACKAGE = __package__
_DEFINITION_FILE = "definition.v1.json"

DEFINITION: JsonDocument = json.loads(
    (resources.files(GRAPH_PACKAGE) / _DEFINITION_FILE).read_text(encoding="utf-8")
)

# The kind of a node that an agent role runs.
_AGENT_NODE_KIND = "agent"

WORKFLOW_NAME: str = str(DEFINITION["name"])
WORKFLOW_VERSION: int = int(DEFINITION["version"])
# The one agent role of the workflow, which answers the message.
(ASSISTANT_ROLE,) = (AgentRole(str(entry["key"])) for entry in DEFINITION["agent_roles"])
# The one agent node of the workflow, whose step answers the message.
(ASSISTANT_NODE,) = (
    str(node["id"]) for node in DEFINITION["nodes"] if node["kind"] == _AGENT_NODE_KIND
)


# The stage of the one agent node, which its step records.
ASSISTANT_STAGE: str = next(
    str(node["stage"]) for node in DEFINITION["nodes"] if node["id"] == ASSISTANT_NODE
)


@dataclass(frozen=True, slots=True)
class AssistanceTool:
    """A tool of the definition as a note of the run shows it: its title, and whether the user
    sees it."""

    key: str
    title: str
    visible: bool


def tool_named(key: str) -> AssistanceTool | None:
    """The tool of the definition with this key; None for a tool that it does not declare."""
    entry = tools().get(key)
    if entry is None:
        return None
    return AssistanceTool(
        key=key, title=str(entry["title"]), visible=entry.get("visible") is not False
    )


def tools() -> dict[str, JsonDocument]:
    """The tools of the definition, keyed by tool."""
    return {str(entry["key"]): entry for entry in DEFINITION["tools"]}


def conversation() -> RoleConversation:
    """The conversation of the one agent role: the thread, and when its older messages are summed
    up."""
    (entry,) = DEFINITION["agent_roles"]
    return role_conversation_of(entry["conversation"])


def prompt_version(role: AgentRole) -> int:
    """The version of the prompt that the definition names for one agent role."""
    roles = {str(entry["key"]): entry for entry in DEFINITION["agent_roles"]}
    return int(roles[role]["prompt_version"])


def max_reads() -> int:
    """How many reads one message may make: the default of `max_reads` in the run parameters."""
    spec = DEFINITION["run_parameters_schema"]["properties"]["max_reads"]
    return int(spec["default"])


def definition_bytes_for(version: int | None = None) -> bytes | None:
    """The exact bytes of one published version of the definition (the current one without a
    version), None when the version was never published."""
    name = _DEFINITION_FILE if version is None else f"definition.v{version}.json"
    return package_file_bytes(GRAPH_PACKAGE, name)
