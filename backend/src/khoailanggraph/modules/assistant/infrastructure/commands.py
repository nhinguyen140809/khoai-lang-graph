"""What a command of an answer may open in a project, read through the session of the reply."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.adapters import project_artifact_reads
from khoailanggraph.modules.assistant.application.ports import CommandTargets
from khoailanggraph.modules.runs.adapters import project_run_reads

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId


class SqlCommandTargets(CommandTargets):
    """The documents, the items and the reviews of a project, read through a session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def has_artifact(self, project_id: ProjectId, artifact_id: ArtifactId) -> bool:
        """See the port."""
        reads = project_artifact_reads(self._session)
        return await reads.artifact_in_project(project_id, artifact_id) is not None

    async def has_item(self, project_id: ProjectId, item_id: ItemId) -> bool:
        """See the port."""
        reads = project_artifact_reads(self._session)
        return await reads.item_in_project(project_id, item_id) is not None

    async def has_review_waiting(self, project_id: ProjectId) -> bool:
        """See the port."""
        return await project_run_reads(self._session).has_review_waiting(project_id)
