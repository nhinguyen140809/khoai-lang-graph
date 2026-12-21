"""Workflow definition version 2: the canonical JSON file, with accessors.

The committed `definition.v2.json` beside this module is the single description
of the graph: the name a run records, the entry points, the agent roles and
their prompt versions, the stages, the nodes with their checkpoint options,
the edges, the artifact and item kinds, the link types, the tools, the acts that a stage or a tool
names (their catalog is shared by the workflows, see `agents/shared`), the value lists, the
directive kinds, the export templates, and the schemas of the run parameters
and the workflow state. The file is a copy of `docs/workflow/`; run
`scripts/sync_from_docs.py` after a change there. A file never changes once
runs used it (runs and clients cache a version forever); version N+1 is a new file.

Version 2 adds the research stage between the planner and the persona
generator (MAJ-EVAL, arXiv:2507.21028): a corpus builder curates real
documents (member uploads first, live search after), a miner extracts
stakeholder observations with verbatim evidence, and the persona generator
(prompt v2) grounds every persona in those observations. It keeps everything
version 1 has. `definition.v1.json` stays committed, as the version a run of
version 1 used.

Version 2 puts every agent role on a prompt that names the topics of the common settings it reads,
instead of the whole common settings, and lets the persona generator and the requirement engineer
ask before they write: `ask_personas` and `ask_spec` come before the agent writes its document, as
`checkpoint_plan` comes before the plan.

The raw lists of the file are keyed here into the mappings the checks in
`domain/rules.py` and `domain/links.py` take, so no caller re-keys them.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

from khoailanggraph.domain.entry_rules import DefinitionRules

_PACKAGE = "khoailanggraph.agents.requirements_engineering"
_DEFINITION_FILE = "definition.v2.json"

DEFINITION: dict[str, Any] = json.loads(
    (resources.files(_PACKAGE) / _DEFINITION_FILE).read_text(encoding="utf-8")
)

WORKFLOW_NAME: str = str(DEFINITION["name"])
WORKFLOW_VERSION: int = int(DEFINITION["version"])


def definition_bytes() -> bytes:
    """The exact bytes of the canonical definition file (schema export gate)."""
    return (resources.files(_PACKAGE) / _DEFINITION_FILE).read_bytes()


def definition_bytes_for(version: int) -> bytes | None:
    """The exact bytes of one published definition version, None when absent.

    GET /workflow/definition serves any version a run may have used
    (API.md §5: `?version=` reads an older one, cached immutably), so the
    published files stay readable beside the current one.
    """
    try:
        return (resources.files(_PACKAGE) / f"definition.v{version}.json").read_bytes()
    except FileNotFoundError:
        return None


def _keyed(name: str) -> dict[str, dict[str, Any]]:
    """A list of `{key: ...}` entries of the definition, keyed by that key."""
    return {str(entry["key"]): entry for entry in DEFINITION[name]}


def value_lists() -> dict[str, list[dict[str, Any]]]:
    """Every named value list of the definition: name -> its value entries."""
    return {str(entry["key"]): list(entry.get("values", [])) for entry in DEFINITION["value_lists"]}


def tools() -> dict[str, dict[str, Any]]:
    """The tools of the definition, keyed by tool. A definition may have none."""
    return {str(entry["key"]): entry for entry in DEFINITION.get("tools", [])}


def artifact_kinds() -> dict[str, dict[str, Any]]:
    """The artifact kinds of the definition, keyed by kind."""
    return {str(entry["kind"]): entry for entry in DEFINITION["artifact_kinds"]}


def item_kinds() -> dict[str, dict[str, Any]]:
    """The item kinds of the definition, keyed by kind."""
    return {str(entry["kind"]): entry for entry in DEFINITION["item_kinds"]}


def link_types() -> dict[str, dict[str, Any]]:
    """The link types of the definition, keyed by link type."""
    return _keyed("link_types")


def agent_roles() -> dict[str, dict[str, Any]]:
    """The agent roles of the definition, keyed by role."""
    return _keyed("agent_roles")


def stages() -> list[str]:
    """The stage keys, in the order of the definition."""
    return [str(entry["key"]) for entry in DEFINITION["stages"]]


def nodes() -> dict[str, dict[str, Any]]:
    """The nodes of the definition, keyed by node id."""
    return {str(entry["id"]): entry for entry in DEFINITION["nodes"]}


def edges() -> list[dict[str, Any]]:
    """The edges of the definition, in file order."""
    return list(DEFINITION["edges"])


def checkpoint_nodes() -> dict[str, dict[str, Any]]:
    """Only the checkpoint nodes, keyed by node id."""
    return {node_id: node for node_id, node in nodes().items() if node.get("kind") == "checkpoint"}  # noqa: PLR2004 - older than the rule


def agent_nodes() -> dict[str, dict[str, Any]]:
    """Only the agent nodes, keyed by node id."""
    return {node_id: node for node_id, node in nodes().items() if node.get("kind") == "agent"}  # noqa: PLR2004 - older than the rule


def node_of_edge_options(node_id: str) -> list[dict[str, Any]]:
    """The options of a checkpoint node (empty for other nodes)."""
    return list(nodes().get(node_id, {}).get("options", []))


def persona_aspects() -> list[dict[str, Any]]:
    """The aspects that every persona is scored on, defined by the system (the first tier)."""
    return [dict(entry) for entry in DEFINITION.get("persona_aspects", [])]


def question_rules() -> dict[str, int]:
    """The limits of the questions that an agent puts to the user: `max_questions` at one
    checkpoint, and `min_choices` to `max_choices` choices for a selection."""
    return {key: int(value) for key, value in DEFINITION["question_rules"].items()}


def questions_key(ask_node: str) -> str:
    """The review brief where the questions of an `ask` checkpoint wait: the brief of the review
    that it comes before (`asks_before`), or its own when no review follows it."""
    return str(nodes()[ask_node].get("asks_before") or ask_node)


def run_parameters_schema() -> dict[str, Any]:
    """The JSON Schema of the run config `parameters` of this definition."""
    return dict(DEFINITION["run_parameters_schema"])


def state_schema() -> dict[str, Any]:
    """The JSON Schema of the workflow state of this definition."""
    return dict(DEFINITION["state_schema"])


def definition_rules() -> DefinitionRules:
    """What the rules of a change need to know of the definition in use."""
    return DefinitionRules(
        artifact_kinds=artifact_kinds(), link_types=link_types(), value_lists=value_lists()
    )
