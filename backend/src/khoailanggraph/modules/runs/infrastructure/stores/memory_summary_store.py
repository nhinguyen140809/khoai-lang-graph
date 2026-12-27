"""The summaries of long conversations in the database for a walk: the rows of `memory_summaries`,
read and added with the synchronous session of the walk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from khoailanggraph.modules.runs.application.run_state.memory_summary_store import (
    MemorySummaryStore,
)
from khoailanggraph.modules.runs.domain.memory_summary import MemoryScope, MemorySummary
from khoailanggraph.modules.runs.infrastructure.tables import MemorySummaryRow

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy import Select
    from sqlalchemy.orm import Session


class SqlMemorySummaryStore(MemorySummaryStore):
    """The summaries, read and added through the session of a walk; it flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def latest(self, scope: MemoryScope) -> MemorySummary | None:
        """See the port."""
        query = _of_scope(scope).order_by(MemorySummaryRow.created_at.desc()).limit(1)
        row = self._session.scalars(query).first()
        return None if row is None else _summary_of(row)

    def add(self, summary: MemorySummary) -> None:
        """See the port."""
        same_parts = _of_scope(summary.scope).where(
            MemorySummaryRow.last_source_id == summary.last_source_id
        )
        if self._session.scalars(same_parts).first() is not None:
            return
        self._session.add(_row_of(summary))
        self._session.flush()

    def forget_created_in(self, step_ids: Collection[UUID]) -> None:
        """See the port."""
        if step_ids:
            self._session.execute(
                delete(MemorySummaryRow).where(MemorySummaryRow.created_in_step_id.in_(step_ids))
            )


def _of_scope(scope: MemoryScope) -> Select[MemorySummaryRow]:
    role = MemorySummaryRow.agent_role
    return select(MemorySummaryRow).where(
        MemorySummaryRow.scope_kind == scope.kind,
        MemorySummaryRow.scope_id == scope.scope_id,
        role.is_(None) if scope.agent_role is None else role == scope.agent_role,
    )


def _summary_of(row: MemorySummaryRow) -> MemorySummary:
    return MemorySummary(
        id=row.id,
        project_id=row.project_id,
        scope=MemoryScope(kind=row.scope_kind, scope_id=row.scope_id, agent_role=row.agent_role),
        first_source_id=row.first_source_id,
        last_source_id=row.last_source_id,
        content=row.content,
        model_id=row.model_id,
        prompt_version=row.prompt_version,
        created_in_step_id=row.created_in_step_id,
        created_at=row.created_at,
    )


def _row_of(summary: MemorySummary) -> MemorySummaryRow:
    return MemorySummaryRow(
        id=summary.id,
        project_id=summary.project_id,
        scope_kind=summary.scope.kind,
        scope_id=summary.scope.scope_id,
        agent_role=summary.scope.agent_role,
        first_source_id=summary.first_source_id,
        last_source_id=summary.last_source_id,
        content=summary.content,
        model_id=summary.model_id,
        prompt_version=summary.prompt_version,
        created_in_step_id=summary.created_in_step_id,
        created_at=summary.created_at,
    )


def memory_summary_store(session: Session) -> MemorySummaryStore:
    """The summaries of long conversations, read and changed through the synchronous session of a
    walk."""
    return SqlMemorySummaryStore(session)
