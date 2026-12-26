"""The messages that the assistant handed on to the workflow, kept through the session of the
caller, in its transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.application.ports import HandedOnLog
from khoailanggraph.modules.assistant.infrastructure.tables import HandedOnMessageRow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
    from khoailanggraph.shared.types.user_id import UserId


class SqlHandedOnLog(HandedOnLog):
    """One row of `HandedOnMessageRow` per message handed on."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        user_id: UserId,
        project_id: ProjectId,
        thread_id: ThreadId,
        kind: DecisionKind,
        model_id: str,
    ) -> None:
        """See the port."""
        row = HandedOnMessageRow(
            user_id=user_id,
            project_id=project_id,
            thread_id=thread_id,
            kind=kind,
            model_id=model_id,
        )
        self._session.add(row)
        await self._session.flush()


def handed_on_log(session: AsyncSession) -> HandedOnLog:
    """The log of the messages handed on to the workflow, over the session of the caller."""
    return SqlHandedOnLog(session)
