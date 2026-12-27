"""The summaries of long conversations: one per run of parts, the newest read first."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session

from khoailanggraph.modules.runs.domain.memory_summary import MemoryScope, MemorySummary
from khoailanggraph.modules.runs.infrastructure.project_data_eraser import RunsProjectDataEraser
from khoailanggraph.modules.runs.infrastructure.stores.memory_summary_store import (
    SqlMemorySummaries,
    SqlMemorySummaryStore,
)
from khoailanggraph.modules.runs.infrastructure.tables import MemorySummaryRow
from khoailanggraph.modules.workflow import SummaryScope
from khoailanggraph.shared.agents.memory import MemorySummaryRecord
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

NOW = datetime(2026, 12, 27, tzinfo=UTC).replace(tzinfo=None)
PROJECT = ProjectId(uuid4())
INTERVIEW = MemoryScope(kind=MemoryScopeKind.INTERVIEW, scope_id=uuid4())
THREAD = MemoryScope(kind=MemoryScopeKind.THREAD, scope_id=uuid4())


@pytest.fixture
def store() -> SqlMemorySummaryStore:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return SqlMemorySummaryStore(Session(engine))


def _summary(
    last: UUID,
    content: str = "what was said",
    scope: MemoryScope = INTERVIEW,
    minutes: int = 0,
    project: ProjectId = PROJECT,
) -> MemorySummary:
    return MemorySummary(
        id=uuid4(),
        project_id=project,
        scope=scope,
        first_source_id=uuid4(),
        last_source_id=last,
        content=content,
        model_id="openai:model",
        prompt_version=1,
        created_in_step_id=uuid4(),
        created_at=NOW + timedelta(minutes=minutes),
    )


def test_the_newest_summary_of_a_conversation_is_read(store: SqlMemorySummaryStore) -> None:
    store.add(_summary(uuid4(), "older"))
    store.add(_summary(uuid4(), "newer", minutes=5))
    store.add(_summary(uuid4(), "of another", THREAD, 9))

    latest = store.latest(INTERVIEW)

    assert latest is not None
    assert latest.content == "newer"


def test_a_conversation_without_a_summary_has_none(store: SqlMemorySummaryStore) -> None:
    assert store.latest(INTERVIEW) is None


def test_a_summary_of_the_same_parts_is_kept_once(store: SqlMemorySummaryStore) -> None:
    last = uuid4()
    store.add(_summary(last, "first"))
    store.add(_summary(last, "second", minutes=5))

    latest = store.latest(INTERVIEW)

    assert latest is not None
    assert latest.content == "first"


def _role_run(run_id: UUID, role: str) -> MemoryScope:
    return MemoryScope(kind=MemoryScopeKind.ROLE_RUN, scope_id=run_id, agent_role=AgentRole(role))


def test_the_summary_of_one_role_is_not_read_for_another(store: SqlMemorySummaryStore) -> None:
    run_id = uuid4()
    analyst = _role_run(run_id, "analyst")
    validator = _role_run(run_id, "validator")
    store.add(_summary(uuid4(), "of the analyst", analyst))

    assert store.latest(validator) is None
    assert store.latest(analyst) is not None


@pytest.mark.parametrize(
    ("kind", "role"),
    [(MemoryScopeKind.ROLE_RUN, None), (MemoryScopeKind.THREAD, AgentRole("analyst"))],
)
def test_only_the_summary_of_the_recaps_of_a_role_names_the_role(
    kind: MemoryScopeKind, role: AgentRole | None
) -> None:
    with pytest.raises(ValueError, match="names the role"):
        MemoryScope(kind=kind, scope_id=uuid4(), agent_role=role)


@pytest.mark.parametrize(("content", "version"), [(" ", 1), ("said", 0)])
def test_a_summary_has_content_and_a_prompt_version(content: str, version: int) -> None:
    with pytest.raises(ValueError, match=r"content|version"):
        MemorySummary(
            id=uuid4(),
            project_id=PROJECT,
            scope=INTERVIEW,
            first_source_id=uuid4(),
            last_source_id=uuid4(),
            content=content,
            model_id="openai:model",
            prompt_version=version,
            created_in_step_id=None,
            created_at=NOW,
        )


async def test_the_summaries_of_a_project_are_erased_with_it() -> None:
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    other = ProjectId(uuid4())
    async with AsyncSession(engine) as db:
        await db.run_sync(lambda session: SqlMemorySummaryStore(session).add(_summary(uuid4())))
        await db.run_sync(
            lambda session: SqlMemorySummaryStore(session).add(_summary(uuid4(), project=other))
        )

        await RunsProjectDataEraser(db).erase(PROJECT)

        left = (await db.scalars(sa.select(MemorySummaryRow.project_id))).all()
    await engine.dispose()
    assert left == [other]


def test_the_summaries_that_taken_back_steps_made_are_deleted(
    store: SqlMemorySummaryStore,
) -> None:
    kept, taken_back = _summary(uuid4(), "kept"), _summary(uuid4(), "taken back", minutes=5)
    store.add(kept)
    store.add(taken_back)

    assert taken_back.created_in_step_id is not None
    store.forget_created_in({taken_back.created_in_step_id})

    assert store.latest(INTERVIEW) == kept


def test_a_step_reads_the_latest_summary_by_the_scope_of_the_workflow(
    store: SqlMemorySummaryStore,
) -> None:
    summary = _summary(uuid4(), "what was said")
    store.add(summary)
    steps = SqlMemorySummaries(store)

    latest = steps.latest_summary(SummaryScope(MemoryScopeKind.INTERVIEW, str(INTERVIEW.scope_id)))

    assert latest == MemorySummaryRecord(
        str(summary.first_source_id), str(summary.last_source_id), "what was said"
    )
    assert steps.latest_summary(SummaryScope(MemoryScopeKind.INTERVIEW, str(uuid4()))) is None
