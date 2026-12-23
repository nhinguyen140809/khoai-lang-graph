"""The reviews that wait for the user, as the artifacts ask whether one opens a document to
edits."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.domain.statuses import InterruptStatus
from khoailanggraph.features.runs.models import InterruptRow, RunRow
from khoailanggraph.modules.artifacts import OpenReviews
from khoailanggraph.platform.json_bytes import read_list
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


class SqlOpenReviews(OpenReviews):
    """The pending interrupts of the interrupted runs, read with one database session."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def allow_edits_of(self, project_id: UUID, artifact_id: UUID) -> bool:
        """Whether a pending interrupt of an interrupted run of the project allows edits and
        lists the artifact among the ones it reviews."""
        waiting = await self._db.scalars(
            select(InterruptRow)
            .join(RunRow, RunRow.id == InterruptRow.run_id)
            .where(
                RunRow.project_id == project_id,
                RunRow.status == RunStatus.INTERRUPTED,
                InterruptRow.status == InterruptStatus.PENDING,
                InterruptRow.allow_edits.is_(True),
            )
        )
        listed = (read_list(row.artifacts_json) for row in waiting.all())
        return any(
            str(artifact_id) in {str(entry.get("artifact_id")) for entry in artifacts}
            for artifacts in listed
        )
