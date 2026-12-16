"""The store refuses a link that an agent writes when it breaks a rule of the links, as it does
for an edit of the user: no entry is derived from itself or depends on itself through a chain."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from khoailanggraph.domain.errors import IntegrityError
from khoailanggraph.features.artifacts.models import ArtifactItemRow, TraceLinkRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from support.api_helpers import seeded_run
from support.params import as_params

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient


@dataclass(frozen=True)
class LoopCase:
    name: str
    link_type: str
    pending: str | None = None


LOOP_CASES = [
    LoopCase("two requirements that depend on each other", "depends_on"),
    LoopCase("a replacement that replaces what replaced it", "supersedes"),
]


@pytest.mark.parametrize("case", as_params(LOOP_CASES))
async def test_an_agent_cannot_close_a_loop_of_an_acyclic_link_type(
    case: LoopCase, file_app: FastAPI, file_client: AsyncClient
) -> None:
    project_id, _thread_id = await seeded_run(file_client)
    with Session(file_app.state.sync_engine) as session:
        requirements = session.scalars(
            select(ArtifactItemRow.id).where(
                ArtifactItemRow.project_id == UUID(project_id),
                ArtifactItemRow.kind == "spec_requirement",
                ArtifactItemRow.deleted_at.is_(None),
            )
        ).all()
        linked = {
            frozenset((row.source_item_id, row.target_item_id))
            for row in session.scalars(
                select(TraceLinkRow).where(
                    TraceLinkRow.link_type == case.link_type, TraceLinkRow.deleted_at.is_(None)
                )
            )
        }
        first, second = next(
            (a, b)
            for a, b in itertools.combinations(requirements, 2)
            if frozenset((a, b)) not in linked
        )
        sink = SqlArtifactSink(file_app.state.sync_engine)
        sink.bind(session)
        sink.add_link(source_id=str(first), target_id=str(second), link_type=case.link_type)

        with pytest.raises(IntegrityError):
            sink.add_link(source_id=str(second), target_id=str(first), link_type=case.link_type)
