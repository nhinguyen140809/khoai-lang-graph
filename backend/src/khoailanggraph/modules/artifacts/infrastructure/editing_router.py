"""The routes that change an artifact and its items. Each one applies only while a review that
allows edits waits for the user, and responds 409 invalid_state otherwise."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict

from khoailanggraph.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.modules.artifacts.application.edit_window import check_edits_open
from khoailanggraph.modules.artifacts.application.ports import OpenReviews  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure import (
    access,
    editing,
    revisions,
    schemas,
    service,
)
from khoailanggraph.modules.artifacts.infrastructure.dependencies import (
    OwnedArtifact,
    OwnedItem,
    OwnedItemOrDeleted,
    OwnsArtifact,
    Reviews,
    UnitOfWorkOf,
    WorkflowDocumentsOf,
)
from khoailanggraph.modules.artifacts.infrastructure.reading_router import get_item
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactRow
from khoailanggraph.platform import origin as origins
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import Page
from khoailanggraph.platform.http.paths import path_to
from khoailanggraph.platform.json_bytes import json_bytes
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    validation_failed,
    version_conflict,
)

router = APIRouter()


async def _check_edits_open(reviews: OpenReviews, artifact: ArtifactRow) -> None:
    await check_edits_open(reviews, artifact.project_id, artifact.id)


class PatchItemBody(BaseModel):
    """PATCH /items/{id}: content fields and/or review_status."""

    model_config = ConfigDict(extra="forbid")

    content: dict[str, Any] | None = None
    review_status: str | None = None


@router.patch("/items/{item_id}")
@raises(ErrorCode.INVALID_STATE, ErrorCode.VERSION_CONFLICT)
async def patch_item(
    item_id: UUID,
    row: OwnedItem,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
    unit_of_work_of: UnitOfWorkOf,
    workflow_documents: WorkflowDocumentsOf,
    body: PatchItemBody,
    if_match: Annotated[str | None, Header()] = None,
) -> schemas.Item:
    """Edit an item: `If-Match` with another version answers 409; an item takes changes
    only while a review that allows edits waits for the user (409 invalid_state)."""
    current = await service.get_item(db, item_id)
    await _check_edits_open(reviews, await access.artifact_of(db, row, user.id))
    wanted = (if_match or "").strip('"')
    if if_match is not None and wanted not in {str(current.version), f'"v{current.version}"'}:
        msg = messages.AT_VERSION.format(what="item", version=current.version)
        raise version_conflict(msg)
    merged = {**current.content, **(body.content or {})}
    if body.content is not None:
        plan_values = await db.run_sync(
            lambda session: unit_of_work_of(session).offered_values(row)
        )
        value_lists = workflow_documents.rules().value_lists
        errors = service.validate_item_content(str(row.kind), merged, plan_values, value_lists)
        if errors:
            raise validation_failed(messages.CONTENT_INVALID, errors)
    by = origins.Origin.of_user(UUID(str(user.id)))
    row.content_json = json_bytes(merged)
    if body.review_status is not None:
        row.review_status = ReviewStatus(body.review_status)
    row.version += 1
    origins.write(row, "updated", by)
    row.updated_at = utcnow()
    await db.flush()
    db.add(revisions.item_revision_row(row, ChangeReason.USER_EDIT, by))
    await db.flush()
    artifact = await db.get(ArtifactRow, row.artifact_id)
    if artifact is not None:
        await db.run_sync(
            lambda session: revisions.bump_artifact(session, artifact, ChangeReason.USER_EDIT, by)
        )
    return await service.get_item(db, item_id)


def _by(user: Any) -> origins.Origin:  # noqa: ANN401 - older than the rule
    return origins.Origin.of_user(UUID(str(user.id)))


@router.patch("/artifacts/{artifact_id}")
@raises(ErrorCode.INVALID_STATE, ErrorCode.VERSION_CONFLICT)
async def patch_artifact(
    artifact_id: UUID,
    artifact: OwnedArtifact,
    body: schemas.ArtifactPatch,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
    unit_of_work_of: UnitOfWorkOf,
    if_match: Annotated[str | None, Header()] = None,
) -> schemas.Artifact:
    """Change the title, summary, content or review status of an artifact."""
    await _check_edits_open(reviews, artifact)
    fields = {key: getattr(body, key) for key in body.model_fields_set}
    by = _by(user)
    await db.run_sync(
        lambda session: editing.patch_artifact(
            unit_of_work_of(session), artifact_id, fields=fields, if_match=if_match, by=by
        )
    )
    return await service.get_artifact(db, artifact_id)


@router.get("/artifacts/{artifact_id}/revisions", dependencies=[OwnsArtifact])
async def list_artifact_revisions(
    artifact_id: UUID,
    db: deps.DbSession,
) -> Page[schemas.ArtifactRevision]:
    """The versions of an artifact, newest first, each with its content."""
    return Page(items=await revisions.artifact_revisions(db, artifact_id), next_cursor=None)


@router.post("/artifacts/{artifact_id}/restore")
@raises(ErrorCode.INVALID_STATE)
async def restore_artifact(
    artifact_id: UUID,
    artifact: OwnedArtifact,
    body: schemas.RestoreBody,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
) -> schemas.Artifact:
    """Make an old version of the artifact and of its items current again, as new versions."""
    await _check_edits_open(reviews, artifact)
    by = _by(user)
    await db.run_sync(
        lambda session: editing.restore_artifact(session, artifact_id, body.version, by)
    )
    return await service.get_artifact(db, artifact_id)


@router.post("/artifacts/{artifact_id}/items", status_code=HTTPStatus.CREATED)
@raises(ErrorCode.INVALID_STATE)
async def create_item(
    artifact_id: UUID,
    artifact: OwnedArtifact,
    body: schemas.CreateItemBody,
    request: Request,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
    unit_of_work_of: UnitOfWorkOf,
    response: Response,
) -> schemas.Item:
    """Create an item or a section by hand; the server gives it its key and puts it last under
    its parent."""
    await _check_edits_open(reviews, artifact)
    by = _by(user)
    row = await db.run_sync(
        lambda session: editing.create_item(
            unit_of_work_of(session),
            artifact_id,
            kind=body.kind,
            content=body.content,
            parent_item_id=body.parent_item_id,
            by=by,
        )
    )
    response.headers["Location"] = path_to(request, get_item, item_id=row.id)
    return await service.get_item(db, row.id)


@router.post("/artifacts/{artifact_id}/items/reorder", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.INVALID_STATE)
async def reorder_items(
    artifact_id: UUID,
    artifact: OwnedArtifact,
    body: schemas.ReorderBody,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
) -> Response:
    """Change the order of the items under one parent."""
    await _check_edits_open(reviews, artifact)
    by = _by(user)
    await db.run_sync(
        lambda session: editing.reorder_items(
            session, artifact_id, parent_item_id=body.parent_item_id, ids=body.ids, by=by
        )
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.delete("/items/{item_id}", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.INVALID_STATE)
async def delete_item(
    item_id: UUID,
    item: OwnedItem,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
) -> Response:
    """Soft delete an item: it leaves the lists and its versions stay readable."""
    await _check_edits_open(reviews, await access.artifact_of(db, item, user.id))
    by = _by(user)
    await db.run_sync(lambda session: editing.delete_item(session, item_id, by))
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post("/items/{item_id}/move")
@raises(ErrorCode.INVALID_STATE)
async def move_item(
    item_id: UUID,
    item: OwnedItem,
    body: schemas.MoveBody,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
    unit_of_work_of: UnitOfWorkOf,
) -> schemas.Item:
    """Move an item, with everything inside it, under another parent of the same artifact."""
    await _check_edits_open(reviews, await access.artifact_of(db, item, user.id))
    by = _by(user)
    await db.run_sync(
        lambda session: editing.move_item(
            unit_of_work_of(session),
            item_id,
            parent_item_id=body.parent_item_id,
            position=body.position,
            by=by,
        )
    )
    return await service.get_item(db, item_id)


@router.post("/items/{item_id}/restore")
@raises(ErrorCode.INVALID_STATE)
async def restore_item(
    item_id: UUID,
    item: OwnedItemOrDeleted,
    body: schemas.RestoreBody,
    user: CurrentUser,
    db: deps.DbSession,
    reviews: Reviews,
) -> schemas.Item:
    """Make an old version of an item current again; it also brings back a deleted item."""
    await _check_edits_open(reviews, await access.artifact_of(db, item, user.id))
    by = _by(user)
    await db.run_sync(lambda session: editing.restore_item(session, item_id, body.version, by))
    return await service.get_item(db, item_id)
