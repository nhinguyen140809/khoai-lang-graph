"""What the artifacts give the modules that read whole documents: the live artifacts of some kinds
in a project, and the live items of each in outline order, at their current versions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


class CurrentDocuments(Protocol):
    """The live artifacts and their items, at their current versions."""

    async def live_artifacts_of_kinds(
        self, project_id: ProjectId, kinds: Collection[ArtifactKind]
    ) -> list[ArtifactEntry]:
        """The live artifacts of a project whose kind is one of `kinds`, in creation order."""
        ...

    async def live_items_in_outline_order(
        self, artifact_ids: Collection[ArtifactId]
    ) -> dict[ArtifactId, list[ItemEntry]]:
        """The live items of each artifact, by the id of the artifact, in outline order: a
        section, then what it contains. An artifact without items has an empty list."""
        ...
