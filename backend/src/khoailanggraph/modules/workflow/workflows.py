"""The workflows the app runs, behind one interface.

`Workflow` is what every workflow has in common: its name, its current version and the definition it
serves for any published version. What a workflow does to execute a run is its own:
`requirements_engineering` walks a graph in the background and may pause at a review, and
`assistance` answers within the request that asked. A workflow whose runs walk a graph is a
`GraphWorkflow`: it gives the graph of each published version, and the execution walks the graph of
the version that a run froze, so a new version of one workflow and a new graph workflow need no
change to the execution. A new workflow is a definition file, a subclass of `Workflow` and a line in
`WORKFLOWS`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.assistance import definition as assistance_definition
from khoailanggraph.modules.workflow.assistance import loop_words as assistance_loop_words
from khoailanggraph.modules.workflow.assistance.context_recipe import ASSISTANT as ASSISTANT_RECIPE
from khoailanggraph.modules.workflow.prompts.prompt_registry import load_cached
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as requirements_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.graph_blueprint import (
    requirements_blueprint,
)
from khoailanggraph.shared.files.prompt_files import load_text
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.stage_name import StageName

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.assistance.definition import AssistanceTool
    from khoailanggraph.modules.workflow.domain.role_conversation import RoleConversation
    from khoailanggraph.modules.workflow.prompts.prompt_registry import LoadedPrompt
    from khoailanggraph.modules.workflow.requirements_graph.graph_blueprint import GraphBlueprint
    from khoailanggraph.shared.agents.context import Recipe
    from khoailanggraph.shared.agents.loop import LoopWords
    from khoailanggraph.shared.kernel.agent_role import AgentRole

# The reasons a graph is not given for a run.
VERSION_NOT_PUBLISHED = "The workflow {name} has no version {version}."
WALKS_NO_GRAPH = "The workflow {name} does not walk a graph."
# The prompt that sums up the older messages of a thread.
THREAD_SUMMARY_PROMPT = "_thread_summary"


class Workflow(ABC):
    """What a client and the server need of a workflow, whatever it does."""

    @property
    @abstractmethod
    def name(self) -> str:
        """The name that its runs store as `workflow_name`."""

    @property
    @abstractmethod
    def version(self) -> int:
        """The version that a new run uses."""

    @abstractmethod
    def definition_bytes_for(self, version: int | None = None) -> bytes | None:
        """The exact bytes of one published version of its definition, the current one without a
        version; None when the version was never published."""


class GraphWorkflow(Workflow):
    """A workflow whose runs walk a graph in the background and may pause at a review."""

    @abstractmethod
    def blueprint_for(self, version: int) -> GraphBlueprint:
        """The nodes and edges of the graph that a run of `version` walks. Raises `ValueError` for
        a version that was never published."""


class RequirementsEngineeringWorkflow(GraphWorkflow):
    """The requirements work of a project: a graph that runs in the background."""

    @property
    def name(self) -> str:  # noqa: D102 - older than the rule
        return requirements_definition.latest_definition().name

    @property
    def version(self) -> int:  # noqa: D102 - older than the rule
        return requirements_definition.latest_definition().version

    def definition_bytes_for(self, version: int | None = None) -> bytes | None:  # noqa: D102 - older than the rule
        if version is None or version == self.version:
            return requirements_definition.definition_bytes()
        return requirements_definition.definition_bytes_for(version)

    def blueprint_for(self, version: int) -> GraphBlueprint:
        """The graph of a version, built from the edges of that version, so a run paused at a
        review resumes on the graph it began with. The functions of the nodes are those of the code,
        which keeps every node of an earlier version."""
        definition = requirements_definition.definition_at(version)
        if definition is None:
            msg = VERSION_NOT_PUBLISHED.format(name=self.name, version=version)
            raise ValueError(msg)
        return requirements_blueprint(definition)


@dataclass(frozen=True)
class AnswerLoop:
    """The loop of the agent of the assistance: what it reads from the loop itself, and the tool
    with which it hands in its decision, with what it reads when the decision is taken."""

    # How many reads one message may make: the default of `max_reads` in the run parameters.
    max_reads: int
    words: LoopWords
    answer_tool: str
    answer_description: str
    handed_in: str


class AssistanceWorkflow(Workflow):
    """The answer to a message about the app: one agent, finished within the request."""

    @property
    def name(self) -> str:  # noqa: D102 - older than the rule
        return assistance_definition.WORKFLOW_NAME

    @property
    def version(self) -> int:  # noqa: D102 - older than the rule
        return assistance_definition.WORKFLOW_VERSION

    def definition_bytes_for(self, version: int | None = None) -> bytes | None:  # noqa: D102, PLR6301 - older than the rule
        return assistance_definition.definition_bytes_for(version)

    @property
    def agent_role(self) -> AgentRole:
        """The one agent role, which answers the message."""
        return assistance_definition.ASSISTANT_ROLE

    @property
    def agent_node(self) -> NodeId:
        """The one agent node, whose step answers the message."""
        return NodeId(assistance_definition.ASSISTANT_NODE)

    @property
    def agent_stage(self) -> StageName:
        """The stage of the agent node, which its step records."""
        return StageName(assistance_definition.ASSISTANT_STAGE)

    @property
    def context_recipe(self) -> Recipe:
        """The sections of the context that the agent reads, in their order."""
        return ASSISTANT_RECIPE

    @property
    def answer_loop(self) -> AnswerLoop:
        """The loop in which the agent reads and hands in its decision: how many reads it may
        make, what it reads from the loop, and the tool with which it hands in."""
        return AnswerLoop(
            assistance_definition.max_reads(),
            assistance_loop_words.ASSISTANT_LOOP_WORDS,
            assistance_loop_words.ANSWER_SUBMIT,
            assistance_loop_words.ANSWER_SUBMIT_DESCRIPTION,
            assistance_loop_words.ANSWER_HANDED_IN,
        )

    def agent_prompt(self) -> LoadedPrompt:
        """The prompt of the agent role at the version that the definition names."""
        role = self.agent_role
        return load_cached(
            assistance_definition.GRAPH_PACKAGE, role, assistance_definition.prompt_version(role)
        )

    @property
    def conversation(self) -> RoleConversation:
        """The thread that the agent answers in, and when its older messages are summed up."""
        return assistance_definition.conversation()

    def thread_summary_prompt(self) -> str:
        """The prompt that sums up the older messages of a thread, at the version that the
        conversation of the agent names."""
        return load_text(
            assistance_definition.GRAPH_PACKAGE,
            THREAD_SUMMARY_PROMPT,
            self.conversation.summary.prompt_version,
        )

    def tool_named(self, key: str) -> AssistanceTool | None:  # noqa: PLR6301 - read through the workflow
        """The tool of the definition with this key; None for a tool that it does not declare."""
        return assistance_definition.tool_named(key)


REQUIREMENTS_ENGINEERING = RequirementsEngineeringWorkflow()
ASSISTANCE = AssistanceWorkflow()

# The workflow whose runs are the work of a thread: its latest run gives the status of the thread,
# and the chat follows it. A thread has at most one unfinished run of each workflow.
MAIN_WORKFLOW: Workflow = REQUIREMENTS_ENGINEERING

WORKFLOWS: dict[str, Workflow] = {
    workflow.name: workflow for workflow in (REQUIREMENTS_ENGINEERING, ASSISTANCE)
}


def workflow_named(name: str) -> Workflow | None:
    """The workflow of a name, None for a name that no workflow has."""
    return WORKFLOWS.get(name)


def blueprint_of(workflow_name: str, version: int) -> GraphBlueprint:
    """The nodes and edges of the graph that a run of the workflow and version walks. Raises
    `ValueError` for a workflow whose runs walk no graph and for a version never published."""
    named = WORKFLOWS.get(workflow_name)
    if isinstance(named, GraphWorkflow):
        return named.blueprint_for(version)
    raise ValueError(WALKS_NO_GRAPH.format(name=workflow_name))
