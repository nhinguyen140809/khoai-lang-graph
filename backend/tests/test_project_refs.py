"""What a run that continues the work of a project begins with."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.api.container import container_of
from khoailanggraph.domain.entries import ArtifactKind
from khoailanggraph.features.runs.project_refs import ARTIFACT_FIELDS, project_refs
from khoailanggraph.modules.artifacts import change_set_of
from khoailanggraph.modules.artifacts.infrastructure.entry_store import SqlEntryLookup
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactRow
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.platform.db import make_sync_session_factory
from support.api_runs import app, client, open_thread, send_task

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

__all__ = ["app", "client"]


async def test_every_document_that_the_project_holds_is_referred_to(
    client: AsyncClient, app: FastAPI
) -> None:
    await send_task(client, await open_thread(client), [])

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        project = session.scalars(select(ProjectRow)).one()
        refs = project_refs(session, change_set_of(session).entries, project.id)

    assert [name for name in ARTIFACT_FIELDS if not refs.get(name)] == []
    assert refs["interview_transcripts"]


async def test_the_newest_report_is_read_and_not_the_one_with_the_most_versions(
    client: AsyncClient, app: FastAPI
) -> None:
    await send_task(client, await open_thread(client), [])
    kind = ArtifactKind("validation_report")

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        newest = session.scalars(
            select(ArtifactRow)
            .where(ArtifactRow.kind == kind)
            .order_by(ArtifactRow.created_at.desc())
        ).first()
        assert newest is not None
        older = ArtifactRow(
            project_id=newest.project_id,
            kind=kind,
            title="The first validation",
            content_json=newest.content_json,
            version=newest.version + 1,
            created_at=newest.created_at - timedelta(hours=1),
        )
        session.add(older)
        session.flush()

        found = SqlEntryLookup(session).newest_artifact(str(newest.project_id), kind)

        assert found is not None
        assert found.id == str(newest.id)
