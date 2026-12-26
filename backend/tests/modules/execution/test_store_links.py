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

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.recording.journal import SqlRunJournal
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow
from khoailanggraph.shared.kernel.workflow_kinds import LinkType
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
    with Session(container_of(file_app).sync_engine()) as session:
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
        changes = run_unit_of_work(session).change_set()
        changes.add_link(LinkEntry(LinkType(case.link_type), first, second))
        run_unit_of_work(session).save(changes, SqlRunJournal(session))

        with pytest.raises(IntegrityError):
            changes.add_link(LinkEntry(LinkType(case.link_type), second, first))
