"""The routes that read the items and the artifacts of a project, their trace, their revisions and
the kinds of content."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.artifacts.infrastructure import kind_schemas
from khoailanggraph.modules.artifacts.infrastructure.api.dependencies import (
    OwnsArtifact,
    OwnsItemOrDeleted,
    WorkflowDocumentsOf,
)
from khoailanggraph.modules.artifacts.infrastructure.views import artifact_queries as service
from khoailanggraph.modules.artifacts.infrastructure.views import item_views as views
from khoailanggraph.modules.artifacts.infrastructure.views import revision_history, schemas
from khoailanggraph.modules.projects.adapters import OwnsProject
from khoailanggraph.shared.http import deps
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    Cursor,
    Page,
    PageLimit,
)
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId, RunId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.workflow_kinds import (  # noqa: TC001 - FastAPI reads the annotation at run time
    ArtifactKind,
    EntryKind,
    ItemKind,
)
from khoailanggraph.shared.types.errors import (
    ErrorCode,
)


class OutlineShape(StrEnum):
    """How the items of an artifact are listed: one list in outline order, or each item nested
    under its parent."""

    FLAT = "flat"
    TREE = "tree"


router = APIRouter()


@router.get("/projects/{project_id}/items", dependencies=[OwnsProject])
async def search_items(
    project_id: ProjectId,
    db: deps.DbSession,
    *,
    q: Annotated[str, Query()] = "",
    kind: Annotated[ItemKind | None, Query()] = None,
    review_status: Annotated[ReviewStatus | None, Query()] = None,
    run_id: Annotated[RunId | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Item]:
    """Search the items of a project by key or text, with the filters `kind`, `review_status` and
    `run_id` (the items that run created or changed)."""
    items, next_cursor = await service.search_project_items(
        db,
        project_id,
        query=q,
        kind=kind,
        review_status=review_status,
        run_id=run_id,
        limit=limit,
        cursor=cursor,
    )
    return Page.by_position(items=items, next_position=next_cursor)


@router.get("/projects/{project_id}/artifacts", dependencies=[OwnsProject])
async def list_project_artifacts(
    project_id: ProjectId,
    db: deps.DbSession,
    *,
    kind: Annotated[ArtifactKind | None, Query()] = None,
    review_status: Annotated[ReviewStatus | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Artifact]:
    """The artifacts of the project, filtered by kind and review status."""
    artifacts, next_cursor = await service.list_project_artifacts(
        db, project_id, kind=kind, review_status=review_status, limit=limit, cursor=cursor
    )
    return Page.by_position(items=artifacts, next_position=next_cursor)


@router.get("/items/{item_id}/revisions", dependencies=[OwnsItemOrDeleted])
async def item_revisions(
    item_id: ItemId,
    db: deps.DbSession,
) -> Page[schemas.ItemRevision]:
    """Version history of the item, newest first (the TIMELINE view)."""
    history = await revision_history.item_revisions(db, item_id)
    return Page(items=history, next_cursor=None)


@router.get("/artifacts/{artifact_id}/items", dependencies=[OwnsArtifact])
async def list_artifact_items(
    artifact_id: ArtifactId,
    db: deps.DbSession,
    *,
    kind: Annotated[ItemKind | None, Query()] = None,
    review_status: Annotated[ReviewStatus | None, Query()] = None,
    parent_item_id: Annotated[UUID | None, Query()] = None,
    shape: Annotated[OutlineShape, Query()] = OutlineShape.FLAT,
    version: Annotated[int | None, Query(ge=1)] = None,
    cursor: Cursor = 0,
    limit: PageLimit = MAX_LIMIT,
) -> Page[schemas.NestedOutlineItem] | Page[schemas.OutlineItem]:
    """The items of one artifact in outline order; `?shape=tree` nests each item under its
    parent."""
    items, next_cursor = await service.list_artifact_items(
        db,
        artifact_id,
        kind=kind,
        review_status=review_status,
        parent_item_id=parent_item_id,
        version=version,
        limit=limit,
        cursor=cursor,
    )
    if shape is OutlineShape.TREE:
        return Page.by_position(items=views.nested_outline(items), next_position=next_cursor)
    return Page.by_position(items=items, next_position=next_cursor)


@router.get("/artifacts/{artifact_id}", dependencies=[OwnsArtifact])
async def get_artifact(
    artifact_id: ArtifactId,
    db: deps.DbSession,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> schemas.Artifact:
    """One artifact; `?version=` reads any stored version."""
    return await service.get_artifact(db, artifact_id, version)


@router.get("/items/{item_id}", dependencies=[OwnsItemOrDeleted])
async def get_item(
    item_id: ItemId,
    db: deps.DbSession,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> schemas.Item:
    """One item; `?version=` reads any stored version, also of a deleted item. Without it, a
    deleted item answers 404."""
    return await service.get_item(db, item_id, version)


@router.get("/artifact-kinds")
async def list_artifact_kinds(workflow_documents: WorkflowDocumentsOf) -> dict[str, object]:
    """The kinds of artifacts and items of the workflow definition, with their content schemas."""
    return kind_schemas.artifact_kinds_response(workflow_documents)


@router.get("/content-schemas/{kind}/{schema_version}")
@raises(ErrorCode.NOT_FOUND)
async def get_content_schema(
    kind: EntryKind,
    schema_version: int,
    workflow_documents: WorkflowDocumentsOf,
) -> JSONResponse:
    """The content schema of one artifact kind or item kind at one version: to show a document
    stored with an older version. It never changes, so it can be cached for ever."""
    schema = kind_schemas.content_schema_at(workflow_documents, kind, schema_version)
    return JSONResponse(content=schema, headers={"Cache-Control": deps.KEPT_FOREVER})
