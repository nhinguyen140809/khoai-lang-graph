"""What the artifacts need from outside the module."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import (
        ArtifactVersionContent,
        ItemVersionContent,
        StoredArtifactVersion,
        VersionedArtifact,
        VersionedItem,
    )
    from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.modules.artifacts.domain.rules.entry_rules import DefinitionRules
    from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId, RunId
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType


class WorkflowDocuments(Protocol):
    """What the workflow definition in use says of its documents: the kinds of the artifacts and
    the items, the value lists that their contents take, and the rules of a change."""

    @property
    def version(self) -> int:
        """The number of the version of the definition."""
        ...

    def rules(self) -> DefinitionRules:
        """The artifact kinds, the link types and the value lists, as the rules of a change read
        them."""
        ...

    def item_kinds(self) -> Mapping[ItemKind, Mapping[str, object]]:
        """The item kinds, keyed by kind."""
        ...


class ProjectRuns(Protocol):
    """The runs of a project, as a restore of its documents asks of them."""

    async def has_queued_or_running_run(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is queued or running: a step of it runs or is about to."""
        ...


class TraceLinkStore(Protocol):
    """The trace links between the items of a project, read and written in the transaction of the
    change that the artifacts save."""

    def links_from(self, item_id: ItemId) -> list[LinkEntry]:
        """The current links whose source is the item."""
        ...

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> list[LinkEntry]:
        """The current links of one type in a project."""
        ...

    def add_link(
        self,
        link: LinkEntry,
        *,
        project_id: ProjectId,
        target_version: int,
        run_id: RunId | None,
        step_id: UUID | None,
    ) -> None:
        """Keep the link as the current one between its two items, made while the target had
        `target_version`; a current link of the same type between them is removed."""
        ...

    def follow_version(self, item_id: ItemId, version: int) -> None:
        """The item got `version` without a change of its words: a link that was up to date with
        the version before is up to date with this one."""
        ...


class DocumentVersionStore(Protocol):
    """The artifacts and the items of a project with their stored versions, as a restore or a
    deletion reads and writes them, in the transaction of the caller. Each save makes a new version
    of the entry and keeps it with the reason and the origin of the change."""

    def artifact(self, artifact_id: ArtifactId) -> VersionedArtifact | None:
        """The artifact, deleted or not; None when it does not exist."""
        ...

    def live_artifacts_of(self, project_id: ProjectId) -> Sequence[VersionedArtifact]:
        """The artifacts of the project that are not deleted."""
        ...

    def item(self, item_id: ItemId) -> VersionedItem | None:
        """The item, deleted or not; None when it does not exist."""
        ...

    def items_of(self, artifact_id: ArtifactId) -> Sequence[VersionedItem]:
        """Every item of the artifact, the deleted ones included."""
        ...

    def artifact_version(
        self, artifact_id: ArtifactId, version: int
    ) -> ArtifactVersionContent | None:
        """What a stored version of the artifact keeps; None when it has no such version."""
        ...

    def artifact_versions(self, artifact_id: ArtifactId) -> Sequence[StoredArtifactVersion]:
        """The stored versions of the artifact, the newest first."""
        ...

    def item_version(self, item_id: ItemId, version: int) -> ItemVersionContent | None:
        """What a stored version of the item keeps; None when it has no such version."""
        ...

    def save_item(
        self, item: VersionedItem, reason: ChangeReason, by: Origin, now: datetime
    ) -> None:
        """Keep the change of the item as its next version."""
        ...

    def save_artifact(
        self, artifact: VersionedArtifact, reason: ChangeReason, by: Origin, now: datetime
    ) -> None:
        """Keep the change of the artifact, or of one of its items, as its next version, with the
        versions of its live items."""
        ...
