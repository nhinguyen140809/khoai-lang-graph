"""The routes of the versions of an artifact and of its items: read them, restore an old one, and
delete an item. A restore and a deletion apply only while no run of the project is queued or
running, and from the version that the user read in `If-Match`."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Header, Response

from khoailanggraph.modules.artifacts.application.user_changes import check_no_step_runs
from khoailanggraph.modules.artifacts.infrastructure import (
    access,
    revisions,
    schemas,
    service,
    user_versions,
)
from khoailanggraph.modules.artifacts.infrastructure.dependencies import (
    OwnedArtifact,
    OwnedItem,
    OwnedItemOrDeleted,
    OwnsArtifact,
    ProjectRunsOf,
)
from khoailanggraph.platform import origin as origins
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import Page
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter()

# The version that the user read, which a restore or a deletion starts from.
ReadVersion = Annotated[str, Header(alias="If-Match")]


@router.get("/artifacts/{artifact_id}/revisions", dependencies=[OwnsArtifact])
async def list_artifact_revisions(
    artifact_id: ArtifactId,
    db: deps.DbSession,
) -> Page[schemas.ArtifactRevision]:
    """The versions of an artifact, newest first, each with its content."""
    return Page(items=await revisions.artifact_revisions(db, artifact_id), next_cursor=None)


@router.post("/artifacts/{artifact_id}/restore")
@raises(ErrorCode.INVALID_STATE, ErrorCode.VERSION_CONFLICT)
async def restore_artifact(
    artifact_id: ArtifactId,
    artifact: OwnedArtifact,
    body: schemas.RestoreBody,
    if_match: ReadVersion,
    user: CurrentUser,
    db: deps.DbSession,
    project_runs: ProjectRunsOf,
) -> schemas.Artifact:
    """Make an old version of the artifact and of its items current again, as new versions."""
    await check_no_step_runs(project_runs, artifact.project_id)
    by = origins.Origin.of_user(user.id)
    await db.run_sync(
        lambda session: user_versions.restore_artifact(
            session, artifact_id, body.version, if_match=if_match, by=by
        )
    )
    return await service.get_artifact(db, artifact_id)


@router.delete("/items/{item_id}", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.INVALID_STATE, ErrorCode.VERSION_CONFLICT)
async def delete_item(
    item_id: ItemId,
    item: OwnedItem,
    if_match: ReadVersion,
    user: CurrentUser,
    db: deps.DbSession,
    project_runs: ProjectRunsOf,
) -> Response:
    """Soft delete an item: it gets a new version and leaves the lists; its versions stay
    readable."""
    await check_no_step_runs(project_runs, (await access.artifact_of(db, item, user.id)).project_id)
    by = origins.Origin.of_user(user.id)
    await db.run_sync(
        lambda session: user_versions.delete_item(session, item_id, if_match=if_match, by=by)
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post("/items/{item_id}/restore")
@raises(ErrorCode.INVALID_STATE, ErrorCode.VERSION_CONFLICT)
async def restore_item(
    item_id: ItemId,
    item: OwnedItemOrDeleted,
    body: schemas.RestoreBody,
    if_match: ReadVersion,
    user: CurrentUser,
    db: deps.DbSession,
    project_runs: ProjectRunsOf,
) -> schemas.Item:
    """Make an old version of an item current again; it also brings back a deleted item."""
    await check_no_step_runs(project_runs, (await access.artifact_of(db, item, user.id)).project_id)
    by = origins.Origin.of_user(user.id)
    await db.run_sync(
        lambda session: user_versions.restore_item(
            session, item_id, body.version, if_match=if_match, by=by
        )
    )
    return await service.get_item(db, item_id)
