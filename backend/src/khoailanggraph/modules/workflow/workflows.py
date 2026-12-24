"""The workflows the app runs, behind one interface.

`Workflow` is what every workflow has in common: its name, its current version and the definition it
serves for any published version. What a workflow does to execute a run is its own:
`requirements_engineering` walks a graph in the background and may pause at a review, and
`assistance` answers within the request that asked. A new workflow is a definition file, a
subclass of `Workflow` and a line in `WORKFLOWS`; see `docs/architecture/assistance.md`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from khoailanggraph.modules.workflow.assistance import definition as assistance_definition
from khoailanggraph.modules.workflow.requirements_engineering import (
    definition as requirements_definition,
)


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


class RequirementsEngineeringWorkflow(Workflow):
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
