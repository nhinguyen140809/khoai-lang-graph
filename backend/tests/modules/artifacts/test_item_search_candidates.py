"""The contract of every adapter that gives the candidates of an item search: it may give more
items than match, never fewer. Each adapter is checked against the items that the ranker keeps
when it reads every live item of the project."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from khoailanggraph.modules.artifacts.domain.item_search import ItemSearchQuery, searchable_text_of
from khoailanggraph.modules.artifacts.infrastructure.keyword_item_ranker import KeywordItemRanker
from khoailanggraph.modules.artifacts.infrastructure.read_models.item_search import (
    SqlItemSearchCandidates,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from pathlib import Path

    from khoailanggraph.modules.artifacts.application.item_search import ItemSearchCandidates

PROJECT = ProjectId(uuid4())
OTHER_PROJECT = ProjectId(uuid4())
REQUIREMENT = ItemKind("spec_requirement")
ISSUE = ItemKind("validation_issue")
# Each adapter of the candidates, built over the session of the test.
ADAPTERS: tuple[Callable[[AsyncSession], ItemSearchCandidates], ...] = (SqlItemSearchCandidates,)
QUERIES = (
    ItemSearchQuery(text="tai khoan"),
    ItemSearchQuery(text='"study room" -cancel'),
    ItemSearchQuery(text="REQ-00"),
    ItemSearchQuery(text="room", kinds=frozenset({ISSUE})),
)


@pytest.fixture
async def session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'items.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as opened:
        await _seed(opened)
        yield opened
    await engine.dispose()


async def _seed(session: AsyncSession) -> None:
    artifacts = {
        project: ArtifactRow(
            project_id=project, kind="requirement_specification", title="Spec", content_json=b"{}"
        )
        for project in (PROJECT, OTHER_PROJECT)
    }
    session.add_all(artifacts.values())
    await session.flush()
    rows = [
        (PROJECT, REQUIREMENT, "REQ-001", {"title": "Đăng nhập bằng tài khoản trường"}, None),
        (PROJECT, REQUIREMENT, "REQ-002", {"title": "Book a study room"}, None),
        (PROJECT, REQUIREMENT, "REQ-003", {"title": "Cancel a study room"}, None),
        (PROJECT, REQUIREMENT, "REQ-004", {"title": "Study room list"}, datetime.now(UTC)),
        (PROJECT, ISSUE, "VLI-001", {"title": "The room of REQ-002 is vague"}, None),
        (OTHER_PROJECT, REQUIREMENT, "REQ-001", {"title": "Study room hours"}, None),
    ]
    session.add_all(
        ArtifactItemRow(
            artifact_id=artifacts[project].id,
            project_id=project,
            kind=kind,
            key=key,
            content_json=json.dumps(content).encode("utf-8"),
            deleted_at=deleted_at,
        )
        for project, kind, key, content, deleted_at in rows
    )
    await session.commit()


async def _matching_keys(session: AsyncSession, query: ItemSearchQuery) -> set[str]:
    """The keys that the ranker keeps among every live item of the project."""
    rows = await SqlItemSearchCandidates(session).candidate_items(
        PROJECT, ItemSearchQuery(text=query.text)
    )
    entries = [entry for entry in rows if query.searches(entry.kind)]
    by_id = {entry.id: entry.key for entry in entries}
    ranked = KeywordItemRanker().rank(
        [searchable_text_of(entry) for entry in entries], query, max_excerpt_chars=None
    )
    return {by_id[match.item_id] for match in ranked}


@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("query", QUERIES)
async def test_the_candidates_hold_every_item_that_matches(
    session: AsyncSession,
    adapter: Callable[[AsyncSession], ItemSearchCandidates],
    query: ItemSearchQuery,
) -> None:
    candidates = await adapter(session).candidate_items(PROJECT, query)

    keys = [item.key for item in candidates]
    assert await _matching_keys(session, query) <= set(keys)
    assert keys == sorted(keys)


@pytest.mark.parametrize("adapter", ADAPTERS)
async def test_the_candidates_are_live_items_of_the_project_and_its_kinds(
    session: AsyncSession, adapter: Callable[[AsyncSession], ItemSearchCandidates]
) -> None:
    query = ItemSearchQuery(text="room", kinds=frozenset({REQUIREMENT}))

    candidates = await adapter(session).candidate_items(PROJECT, query)

    assert all(item.project_id == PROJECT and item.kind == REQUIREMENT for item in candidates)
    assert "REQ-004" not in {item.key for item in candidates}, "a deleted item is not searched"
