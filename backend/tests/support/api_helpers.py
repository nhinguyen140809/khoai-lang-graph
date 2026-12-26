"""Helpers of the API tests that run the scripted workflow and change its documents as its steps
do."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts import Origin
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure.stores.revisions import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.modules.runs.infrastructure.tables import InterruptRow, RunRow
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient
    from sqlalchemy.orm import Session

REGISTER = {"email": "edit@example.com", "password": "secret12", "display_name": "Editor"}
TASK = "I want to build an online platform for university students to find mentors."


async def seeded_run(client: AsyncClient) -> tuple[str, str]:
    """Sign in, create a project and run the workflow once; returns the project and thread ids."""
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    project = await client.post("/projects", json={"name": "Mentors", "output_language": "en"})
    project_id = project.json()["id"]
    thread = await client.post(f"/projects/{project_id}/threads")
    await client.post(f"/threads/{thread.json()['id']}/messages", json={"content": TASK})
    return project_id, thread.json()["id"]


async def open_review(
    app: FastAPI,
    project_id: str,
    *,
    artifact_ids: list[str] | None = None,
    status: str = "interrupted",
) -> None:
    """Put the run of the project at a review: the pending interrupt lists the given artifacts
    (every artifact of the project by default)."""
    async with container_of(app).session_factory()() as session:
        run = (
            await session.scalars(select(RunRow).where(RunRow.project_id == UUID(project_id)))
        ).first()
        assert run is not None
        run.status = RunStatus(status)
        listed = artifact_ids or [
            str(artifact)
            for artifact in (
                await session.scalars(
                    select(ArtifactRow.id).where(ArtifactRow.project_id == UUID(project_id))
                )
            ).all()
        ]
        session.add(
            InterruptRow(
                run_id=run.id,
                node="checkpoint_analysis",
                prompt="Review the documents.",
                artifacts_json=json.dumps(
                    [
                        {"artifact_id": artifact, "kind": "x", "title": "t", "version": 1}
                        for artifact in listed
                    ]
                ).encode(),
            )
        )
        await session.commit()


async def set_run_status(app: FastAPI, project_id: str, status: RunStatus) -> None:
    """Put the run of the project in `status`."""
    async with container_of(app).session_factory()() as session:
        run = (
            await session.scalars(select(RunRow).where(RunRow.project_id == UUID(project_id)))
        ).one()
        run.status = status
        await session.commit()


async def review_item(app: FastAPI, item_id: str, review_status: ReviewStatus) -> None:
    """Give an item a new version with another review status, as a step of the agents writes it:
    the item, its revision and a new version of its artifact."""

    def write(session: Session) -> None:
        item = session.get(ArtifactItemRow, UUID(item_id))
        assert item is not None
        artifact = session.get(ArtifactRow, item.artifact_id)
        assert artifact is not None
        by = Origin.of_agent(AgentRole("validator"))
        item.review_status = review_status
        item.version += 1
        origins.write(item, origins.OriginColumns.UPDATED, by)
        session.flush()
        session.add(item_revision_row(item, ChangeReason.REVIEWED, by))
        session.flush()
        bump_artifact(session, artifact, ChangeReason.REVIEWED, by)

    async with container_of(app).session_factory()() as session:
        await session.run_sync(write)
        await session.commit()
