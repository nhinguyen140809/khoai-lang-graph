"""What a run that continues the work of a project begins with."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactRow
from khoailanggraph.modules.execution.application.walk.project_refs import project_refs
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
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
        refs = project_refs(run_unit_of_work(session).change_set().entries, project.id)

    assert refs.get("elicitation_plan")
    assert refs.get("research_corpus")
    assert refs.get("validation_report")
    assert refs.get("interview_transcripts")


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

        found = run_unit_of_work(session).entries.newest_artifact(newest.project_id, kind)

        assert found is not None
        assert found.id == newest.id


async def test_a_deleted_interview_transcript_is_not_referred_to(
    client: AsyncClient, app: FastAPI
) -> None:
    """A retry deletes the transcripts that the steps after its start wrote; the next run read
    them still."""
    await send_task(client, await open_thread(client), [])

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        project = session.scalars(select(ProjectRow)).one()
        transcripts = session.scalars(
            select(ArtifactRow).where(ArtifactRow.kind == "interview_transcript")
        ).all()
        deleted = transcripts[0]
        deleted.deleted_at = deleted.updated_at
        session.flush()
        refs = project_refs(run_unit_of_work(session).change_set().entries, project.id)

    referred = [ref["artifact_id"] for ref in refs["interview_transcripts"]]
    assert str(deleted.id) not in referred
    assert len(referred) == len(transcripts) - 1
