"""The ledger of the costs in the database, for callers that await and for those that do not; both
run the same statements in the transaction of their session."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.usage.application.ports import CostLedger, SyncCostLedger
from khoailanggraph.modules.usage.domain.cost.cost_entry import CostEntry
from khoailanggraph.modules.usage.domain.cost.usage_totals import COST_DECIMALS, UsageTotals
from khoailanggraph.modules.usage.infrastructure.tables import CostEntryRow
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from sqlalchemy import ColumnElement, Row, Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.user_id import UserId


class SqlCostLedger(CostLedger):
    """The costs in the database, read and written with a session that awaits."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def record(self, entry: CostEntry) -> None:
        """See the port."""
        self._db.add(_row_of(entry))
        await self._db.flush()

    async def entries_of_user_in(
        self, user_id: UserId, start: datetime, end: datetime
    ) -> Sequence[CostEntry]:
        """See the port."""
        rows = await self._db.scalars(_entries_statement(user_id, start, end))
        return [_entry_of(row) for row in rows]

    async def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """See the port."""
        return float(await self._db.scalar(_spent_statement(user_id, start, end)) or 0.0)

    async def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        """See the port."""
        if not source_ids:
            return {}
        rows = await self._db.execute(_sources_statement(source_ids))
        return dict(_totals_of(row) for row in rows)


class SyncSqlCostLedger(SyncCostLedger):
    """The costs in the database, read and written with a session that does not await."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, entry: CostEntry) -> None:
        """See the port."""
        self._session.add(_row_of(entry))
        self._session.flush()

    def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        """See the port."""
        return float(self._session.scalar(_spent_statement(user_id, start, end)) or 0.0)

    def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        """See the port."""
        if not source_ids:
            return {}
        rows = self._session.execute(_sources_statement(source_ids))
        return dict(_totals_of(row) for row in rows)


def cost_ledger(db: AsyncSession) -> CostLedger:
    """The ledger of the costs over the session of the caller."""
    return SqlCostLedger(db)


def sync_cost_ledger(session: Session) -> SyncCostLedger:
    """The ledger of the costs over the session of a caller that does not await."""
    return SyncSqlCostLedger(session)


def _of_user_in(user_id: UserId, start: datetime, end: datetime) -> list[ColumnElement[bool]]:
    return [
        CostEntryRow.user_id == user_id,
        CostEntryRow.occurred_at >= start.replace(tzinfo=None),
        CostEntryRow.occurred_at < end.replace(tzinfo=None),
    ]


def _entries_statement(user_id: UserId, start: datetime, end: datetime) -> Select[CostEntryRow]:
    return select(CostEntryRow).where(*_of_user_in(user_id, start, end))


def _spent_statement(user_id: UserId, start: datetime, end: datetime) -> Select[float]:
    return select(func.sum(CostEntryRow.cost_usd)).where(*_of_user_in(user_id, start, end))


# The sums of the amounts of the costs of each source.
type _SourceSums = tuple[UUID, int, int, int, int, float, int]


def _sources_statement(source_ids: Collection[UUID]) -> Select[*_SourceSums]:
    return (
        select(
            CostEntryRow.source_id,
            func.sum(CostEntryRow.input_tokens),
            func.sum(CostEntryRow.output_tokens),
            func.sum(CostEntryRow.cache_read_tokens),
            func.sum(CostEntryRow.cache_write_tokens),
            func.sum(CostEntryRow.cost_usd),
            func.sum(CostEntryRow.duration_ms),
        )
        .where(CostEntryRow.source_id.in_(list(source_ids)))
        .group_by(CostEntryRow.source_id)
    )


def _totals_of(sums: Row[*_SourceSums]) -> tuple[UUID, UsageTotals]:
    source_id, input_tokens, output_tokens, cache_read, cache_write, cost_usd, duration_ms = sums
    return source_id, UsageTotals(
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
        cache_read_tokens=int(cache_read),
        cache_write_tokens=int(cache_write),
        cost_usd=round(float(cost_usd), COST_DECIMALS),
        duration_ms=int(duration_ms),
    )


def _row_of(entry: CostEntry) -> CostEntryRow:
    return CostEntryRow(
        user_id=entry.user_id,
        project_id=entry.project_id,
        source=entry.source,
        source_id=entry.source_id,
        agent_role=entry.agent_role,
        model_id=entry.model_id,
        input_tokens=entry.usage.input_tokens,
        output_tokens=entry.usage.output_tokens,
        cache_read_tokens=entry.usage.cache_read_tokens,
        cache_write_tokens=entry.usage.cache_write_tokens,
        cost_usd=entry.usage.cost_usd,
        duration_ms=entry.usage.duration_ms,
        occurred_at=entry.occurred_at.replace(tzinfo=None),
    )


def _entry_of(row: CostEntryRow) -> CostEntry:
    return CostEntry(
        user_id=row.user_id,
        project_id=row.project_id,
        source=row.source,
        source_id=row.source_id,
        agent_role=row.agent_role,
        model_id=None if row.model_id is None else ModelId(row.model_id),
        usage=UsageTotals(
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            cache_read_tokens=row.cache_read_tokens,
            cache_write_tokens=row.cache_write_tokens,
            cost_usd=row.cost_usd,
            duration_ms=row.duration_ms,
        ),
        occurred_at=row.occurred_at,
    )
