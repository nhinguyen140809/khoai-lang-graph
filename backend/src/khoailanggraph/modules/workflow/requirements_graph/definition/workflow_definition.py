"""The requirements workflow definition: its published JSON files, and `WorkflowDefinition`, what
one version says and allows.

The committed `definition.v2.json` beside this module is the single description
of the graph: the name a run records, the entry points, the agent roles and
their prompt versions, the stages, the nodes with their checkpoint options,
the edges, the artifact and item kinds, the link types, the tools, the acts that a stage or a tool
names (their catalog is shared by the workflows, in `modules/workflow/definition`), the value lists,
the directive kinds, the export templates, and the schemas of the run parameters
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
instead of the whole common settings. The agents that ask the user do so inside their loops, with
the tool `ask_user`.

A version is read through `WorkflowDefinition`, never as raw JSON: `latest_definition()` is the
version a new run uses, `definition_at(version)` the one a past run used. It keys the raw lists of
the file into the mappings that the rule checks of the artifacts domain take (the content, placement
and link rules, and `links.py`), and derives what several modules of the app need from it (role
names, checkpoint names, defaults of the run parameters, problems of run defaults), so no caller
derives them itself.
"""

from __future__ import annotations

import json
from functools import cache
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.run_context import WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
    AgentRoles,
    AgentTools,
    DefinitionGraph,
    Document,
    DocumentCatalog,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.run_defaults_rules import (
    RunDefaultsRules,
    pause_points,
)
from khoailanggraph.shared.files.package_files import package_file_bytes

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        LinkTypeDefinition,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.workflow_kinds import LinkType

# The package of the requirements graph, whose folders hold its definitions and its prompts.
GRAPH_PACKAGE = __package__.rsplit(".", 1)[0]
# The version that a new run uses.
_LATEST_VERSION = 2


def definition_bytes_for(version: int) -> bytes | None:
    """The exact bytes of one published definition version, None when absent.

    The published files stay readable beside the latest one: a past run is shown with the version
    it used, and a client may keep a version for ever.
    """
    return package_file_bytes(GRAPH_PACKAGE, f"definition.v{version}.json")


def definition_bytes() -> bytes:
    """The exact bytes of the file of the latest version."""
    latest = definition_bytes_for(_LATEST_VERSION)
    if latest is None:
        raise FileNotFoundError(_LATEST_VERSION)
    return latest


@cache
def definition_at(version: int) -> WorkflowDefinition | None:
    """One published version of the definition, None when it was never published."""
    raw = definition_bytes_for(version)
    return None if raw is None else WorkflowDefinition(json.loads(raw.decode("utf-8")))


def latest_definition() -> WorkflowDefinition:
    """The version of the definition that a new run uses."""
    latest = definition_at(_LATEST_VERSION)
    if latest is None:
        raise FileNotFoundError(_LATEST_VERSION)
    return latest


def definition_of_run(workflow_version: int) -> WorkflowDefinition:
    """The version of the definition that a run froze when it started; the latest one for a
    version that was never published."""
    return definition_at(workflow_version) or latest_definition()


def run_definition_of(context: RunContext) -> WorkflowDefinition:
    """The version of the definition that the run of `context` froze when it started."""
    return definition_of_run(context.element(WorkflowVersion).number)


def latest_link_types() -> dict[LinkType, LinkTypeDefinition]:
    """The link types of the version of the definition that a new run uses, keyed by link
    type."""
    return latest_definition().documents.link_types()


class WorkflowDefinition:
    """What one version of the definition says, in five sections."""

    def __init__(self, document: Document) -> None:
        self._document = document
        self.graph = DefinitionGraph(document)
        self.documents = DocumentCatalog(document)
        self.roles = AgentRoles(document)
        self.agent_tools = AgentTools(document)
        self.run_defaults_rules = RunDefaultsRules(document, self.graph, self.roles)

    def pause_points(self) -> list[NodeId]:
        """The nodes at which a run may stop for the user; a run stops at all of them unless its
        `review_checkpoints` names some."""
        return pause_points(self.graph, self.roles)

    @property
    def name(self) -> str:
        """The name that its runs store as `workflow_name`."""
        return str(self._document["name"])

    @property
    def version(self) -> int:
        """The version that its runs store as `workflow_version`."""
        return int(self._document["version"])
