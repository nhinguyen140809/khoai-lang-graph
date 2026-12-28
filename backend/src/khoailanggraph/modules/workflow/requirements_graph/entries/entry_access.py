"""Which artifact kinds the step of a node may read and write.

An agent node reads and writes the kinds that the definition gives its role. A review checkpoint
reads and approves the kinds that it shows. A node of another kind is not limited.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )


class KindNotDeclaredError(Exception):
    """A step read or wrote a kind that the definition does not give its node."""


@dataclass(frozen=True)
class EntryAccess:
    """The kinds a step may read and write; None for any kind."""

    node: NodeId
    reads: frozenset[ArtifactKind] | None = None
    writes: frozenset[ArtifactKind] | None = None

    def check_read(self, kind: ArtifactKind) -> None:
        """Raise `KindNotDeclaredError` when the step may not read `kind`."""
        if self.reads is not None and kind not in self.reads:
            msg = f"{self.node} reads {kind}, which the definition does not let it read"
            raise KindNotDeclaredError(msg)

    def check_write(self, kind: ArtifactKind) -> None:
        """Raise `KindNotDeclaredError` when the step may not write `kind`."""
        if self.writes is not None and kind not in self.writes:
            msg = f"{self.node} writes {kind}, which the definition does not let it write"
            raise KindNotDeclaredError(msg)


# A step that may read and write any kind: no node of the workflow runs it.
ANY_KIND = EntryAccess(NodeId("any"))


def access_of(node_id: NodeId, definition: WorkflowDefinition) -> EntryAccess:
    """The kinds that the step of a node may read and write, as `definition` gives them."""
    node = definition.graph.nodes()[node_id]
    role = definition.graph.role_of(node_id)
    if role is not None:
        spec = definition.roles.agent_roles()[role]
        return EntryAccess(node_id, _kinds(spec.get("reads")), _kinds(spec.get("writes")))
    if node_id in definition.graph.checkpoint_nodes():
        shown = _kinds(node.get("review_artifact_kinds", []))
        return EntryAccess(node_id, shown, shown)
    return EntryAccess(node_id)


def writers_of(kinds: Collection[ArtifactKind], definition: WorkflowDefinition) -> list[NodeId]:
    """The agent nodes whose step writes one of `kinds`, in the order of `definition`."""
    return [
        NodeId(node_id)
        for node_id in definition.graph.nodes()
        if (writes := access_of(NodeId(node_id), definition).writes) is not None
        and node_id not in definition.graph.checkpoint_nodes()
        and writes & set(kinds)
    ]


def _kinds(names: object) -> frozenset[ArtifactKind] | None:
    if not isinstance(names, list):
        return None
    return frozenset(ArtifactKind(str(name)) for name in names)


__all__ = ["ANY_KIND", "EntryAccess", "KindNotDeclaredError", "access_of", "writers_of"]
