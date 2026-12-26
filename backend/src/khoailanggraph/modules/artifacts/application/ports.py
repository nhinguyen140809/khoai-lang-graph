"""What the artifacts need from outside the module."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
    from khoailanggraph.modules.artifacts.domain.entry_rules import DefinitionRules
    from khoailanggraph.shared.types.aggregate_ids import ItemId, ProjectId, RunId
    from khoailanggraph.shared.types.workflow_kinds import ItemKind, LinkType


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
