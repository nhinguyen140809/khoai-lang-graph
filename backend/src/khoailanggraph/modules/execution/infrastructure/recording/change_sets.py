"""The changes of a run: over the artifacts and the trace links that the session of the run reads,
under the rules of the latest workflow definition, and saved in its transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts import WorkflowDocuments
from khoailanggraph.modules.artifacts.adapters import ArtifactUnitOfWork
from khoailanggraph.modules.trace_links.adapters import trace_link_store
from khoailanggraph.modules.workflow import definition_of_run, latest_definition

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.domain.rules.entry_rules import DefinitionRules
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind


class LatestWorkflowDocuments(WorkflowDocuments):
    """What the version of the definition that a new run uses says of its documents."""

    @property
    def version(self) -> int:
        """The number of the version."""
        return latest_definition().version

    def rules(self) -> DefinitionRules:  # noqa: PLR6301 - implements a port
        """The artifact kinds, the link types and the value lists, as the rules of a change read
        them."""
        return latest_definition().documents.rules()

    def item_kinds(self) -> Mapping[ItemKind, Mapping[str, object]]:  # noqa: PLR6301 - implements a port
        """The item kinds, keyed by kind."""
        return latest_definition().documents.item_kinds()


class RunWorkflowDocuments(WorkflowDocuments):
    """What the version of the definition that a run froze says of its documents."""

    def __init__(self, workflow_version: int) -> None:
        self._definition = definition_of_run(workflow_version)

    @property
    def version(self) -> int:
        """The number of the version."""
        return self._definition.version

    def rules(self) -> DefinitionRules:
        """The artifact kinds, the link types and the value lists, as the rules of a change read
        them."""
        return self._definition.documents.rules()

    def item_kinds(self) -> Mapping[ItemKind, Mapping[str, object]]:
        """The item kinds, keyed by kind."""
        return self._definition.documents.item_kinds()


def run_unit_of_work(session: Session, workflow_version: int | None = None) -> ArtifactUnitOfWork:
    """The changes of the artifacts over the session of the run. Without a version, the rules are
    those of the version that a new run uses."""
    documents = (
        LatestWorkflowDocuments()
        if workflow_version is None
        else RunWorkflowDocuments(workflow_version)
    )
    return ArtifactUnitOfWork(session, trace_link_store(session), documents)
