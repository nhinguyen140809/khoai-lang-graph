"""Adding to the log of a run, which a stream of the run reads, outside the walk of the run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.runs.application.ports import RunEventsBesideWalk
from khoailanggraph.modules.runs.application.run_state.run_event_log import RunEventLog
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.database.numbering import insert_numbered, next_number

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.run_event_type import RunEventType


def _last_sequence(run_id: RunId) -> Select[int | None]:
    return select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == run_id)


def _event(
    run_id: RunId,
    sequence: int,
    event: RunEventType,
    data: Mapping[str, object],
    step_id: UUID | None,
) -> RunEventRow:
    return RunEventRow(
        run_id=run_id,
        sequence=sequence,
        step_id=step_id,
        type=event,
        data_json=json_bytes(dict(data)),
    )


def append_event(
    session: Session,
    run_id: RunId,
    event: RunEventType,
    data: Mapping[str, object],
    step_id: UUID | None = None,
) -> int:
    """Write the next event of a run that nothing else writes to now; returns its sequence."""
    row = _event(run_id, next_number(session, _last_sequence(run_id)), event, data, step_id)
    session.add(row)
    session.flush()
    return row.sequence


class SqlRunEventLog(RunEventLog):
    """The log of the runs, written through the synchronous session of its caller."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(
        self,
        run_id: RunId,
        event: RunEventType,
        data: Mapping[str, object],
        step_id: UUID | None = None,
    ) -> int:
        """See the port."""
        return append_event(self._session, run_id, event, data, step_id)

    def last_sequence(self, run_id: RunId) -> int:
        """See the port."""
        return int(self._session.scalar(_last_sequence(run_id)) or 0)


def run_event_log(session: Session) -> RunEventLog:
    """The log of the runs, written through a synchronous session."""
    return SqlRunEventLog(session)


async def append_event_beside_walk(
    session: AsyncSession, run_id: RunId, event: RunEventType, data: Mapping[str, object]
) -> int:
    """Write and commit the next event of a run that may be walking; returns its sequence.

    The session holds no other change: the walk may hold the row of the run while it waits for the
    sequence, so a transaction that held the sequence and waited for the run would stop both.
    """
    row = await session.run_sync(
        lambda sync: insert_numbered(
            sync,
            _last_sequence(run_id),
            lambda sequence: _event(run_id, sequence, event, data, None),
            what="event",
        )
    )
    await session.commit()
    return row.sequence


class SqlRunEventsBesideWalk(RunEventsBesideWalk):
    """The events of a run written apart from its walk, through the session of a request."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def commit_and_append(
        self, run_id: RunId, event: RunEventType, data: Mapping[str, object]
    ) -> int:
        """See the port."""
        await self._session.commit()
        return await append_event_beside_walk(self._session, run_id, event, data)
