"""What a user changes in the documents of a project: a restore of an old version and a deletion
of an item, each only while no step of a run of the project may read or write them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.application.document_versions import DocumentVersions
from khoailanggraph.modules.artifacts.application.user_changes import check_no_step_runs
from khoailanggraph.modules.artifacts.domain.origin import Origin

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.application.document_versions import DocumentVersionUnit
    from khoailanggraph.modules.artifacts.application.ports import (
        DocumentVersionStore,
        ProjectRuns,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.user_id import UserId


class UserDocumentChanges:
    """The restores and the deletions that a user asks for, in the transaction of the request."""

    def __init__(
        self, project_runs: ProjectRuns, versions: DocumentVersionUnit, *, clock: Clock
    ) -> None:
        self._project_runs = project_runs
        self._versions = versions
        self._clock = clock

    async def restore_artifact(
        self,
        project_id: ProjectId,
        artifact_id: ArtifactId,
        version: int,
        *,
        if_match: str,
        user_id: UserId,
    ) -> None:
        """Make an old version of the artifact and of its items current again."""
        await check_no_step_runs(self._project_runs, project_id)
        by = Origin.of_user(user_id)
        await self._versions.write(
            lambda store: self._of(store).restore_artifact(
                artifact_id, version, if_match=if_match, by=by
            )
        )

    async def delete_item(
        self, project_id: ProjectId, item_id: ItemId, *, if_match: str, user_id: UserId
    ) -> None:
        """Hide an item; its versions stay readable."""
        await check_no_step_runs(self._project_runs, project_id)
        by = Origin.of_user(user_id)
        await self._versions.write(
            lambda store: self._of(store).delete_item(item_id, if_match=if_match, by=by)
        )

    async def restore_item(
        self,
        project_id: ProjectId,
        item_id: ItemId,
        version: int,
        *,
        if_match: str,
        user_id: UserId,
    ) -> None:
        """Make an old version of an item current again; it also brings back a deleted item."""
        await check_no_step_runs(self._project_runs, project_id)
        by = Origin.of_user(user_id)
        await self._versions.write(
            lambda store: self._of(store).restore_item(item_id, version, if_match=if_match, by=by)
        )

    def _of(self, store: DocumentVersionStore) -> DocumentVersions:
        return DocumentVersions(store, clock=self._clock)
