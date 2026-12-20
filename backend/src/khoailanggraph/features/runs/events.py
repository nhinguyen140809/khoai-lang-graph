"""Adding to the log of a run, which a stream of the run reads, outside the walk of the run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from khoailanggraph.domain.errors import NotNumberedError
from khoailanggraph.features.runs.models import RunEventRow
from khoailanggraph.platform.json_bytes import json_bytes

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

# How many times an event is written again when the walk of the run took its sequence.
EVENT_SEQUENCE_ATTEMPTS = 8


def _last_sequence(run_id: UUID) -> Select[int]:
    return select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == run_id)


def _event(
    run_id: UUID, last: int | None, event: str, data: Mapping[str, object], step_id: UUID | None
) -> RunEventRow:
    return RunEventRow(
        run_id=run_id,
        sequence=(last or 0) + 1,
        step_id=step_id,
        type=event,
        data_json=json_bytes(dict(data)),
    )


def append_event(
    session: Session,
    run_id: UUID,
    event: str,
    data: Mapping[str, object],
    step_id: UUID | None = None,
) -> int:
    """Write the next event of a run that nothing else writes to now; returns its sequence."""
    row = _event(run_id, session.scalar(_last_sequence(run_id)), event, data, step_id)
    session.add(row)
    session.flush()
    return row.sequence


async def append_event_beside_walk(
    session: AsyncSession, run_id: UUID, event: str, data: Mapping[str, object]
) -> int:
    """Write and commit the next event of a run that may be walking; returns its sequence.

    The session holds no other change: the walk may hold the row of the run while it waits for the
    sequence, so a transaction that held the sequence and waited for the run would stop both.
    """
    for _attempt in range(EVENT_SEQUENCE_ATTEMPTS):
        row = _event(run_id, await session.scalar(_last_sequence(run_id)), event, data, None)
        session.add(row)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            continue
        return row.sequence
    raise NotNumberedError("event")  # noqa: EM101 - the name of what got no number
