"""The routes that read the items and the artifacts of a project, their trace, their revisions and
the kinds of content."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from khoailanggraph.agents.requirements_engineering import latest_definition
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.infrastructure import (
    kind_schemas,
    revisions,
    schemas,
    service,
    traceability_reads,
    views,
)
from khoailanggraph.modules.artifacts.infrastructure.dependencies import (
    OwnedItemOrDeleted,
    OwnsArtifact,
    OwnsItemOrDeleted,
)
from khoailanggraph.modules.projects import OwnsProject
from khoailanggraph.platform.http import deps
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import DEFAULT_LIMIT, MAX_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    not_found,
)

router = APIRouter()


@router.get("/projects/{project_id}/items", dependencies=[OwnsProject])
async def search_items(
    project_id: UUID,
    db: deps.DbSession,
    *,
    q: Annotated[str, Query()] = "",
    kind: Annotated[str | None, Query()] = None,
    review_status: Annotated[str | None, Query()] = None,
    run_id: Annotated[UUID | None, Query()] = None,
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
    return Page(items=items, next_cursor=next_cursor)


@router.get("/projects/{project_id}/artifacts", dependencies=[OwnsProject])
async def list_project_artifacts(
    project_id: UUID,
    db: deps.DbSession,
    *,
    kind: Annotated[str | None, Query()] = None,
    review_status: Annotated[str | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Artifact]:
    """The artifacts of the project, filtered by kind and review status."""
    artifacts, next_cursor = await service.list_project_artifacts(
        db, project_id, kind=kind, review_status=review_status, limit=limit, cursor=cursor
    )
    return Page(items=artifacts, next_cursor=next_cursor)


@router.get("/projects/{project_id}/traceability/matrix", dependencies=[OwnsProject])
async def traceability_matrix(
    project_id: UUID,
    db: deps.DbSession,
) -> schemas.Matrix:
    """Rows of `derived_from` chains from the top of the derivation down to the interview;
    the columns come from the workflow definition."""
    return await traceability_reads.traceability_matrix(db, project_id)


@router.get(
    "/projects/{project_id}/traceability/coverage",
    response_model_exclude_none=True,
    dependencies=[OwnsProject],
)
async def traceability_coverage(
    project_id: UUID,
    db: deps.DbSession,
) -> schemas.Coverage:
    """The items that need attention: requirements with no user story, requirements
    with no source, and items whose links to a changed target need a check."""
    return await traceability_reads.traceability_coverage(db, project_id)


@router.get("/items/{item_id}/revisions", dependencies=[OwnsItemOrDeleted])
async def item_revisions(
    item_id: UUID,
    db: deps.DbSession,
) -> Page[schemas.ItemRevision]:
    """Version history of the item, newest first (the TIMELINE view)."""
    history = await revisions.item_revisions(db, item_id)
    return Page(items=history, next_cursor=None)


@router.get("/items/{item_id}/trace", dependencies=[OwnsItemOrDeleted])
async def item_trace(
    item_id: UUID,
    db: deps.DbSession,
    *,
    direction: Annotated[str, Query()] = "both",
    depth: Annotated[int, Query(ge=1, le=100)] = 5,
) -> schemas.Trace:
    """The chain of one item: the items found and the links between them, walked `depth`
    links backward (where it came from), forward (what was built from it) or both."""
    return await traceability_reads.item_trace(db, item_id, direction=direction, depth=depth)


@router.get("/artifacts/{artifact_id}/trace", dependencies=[OwnsArtifact])
async def artifact_trace(
    artifact_id: UUID,
    db: deps.DbSession,
    *,
    direction: Annotated[str, Query()] = "both",
    depth: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> schemas.Trace:
    """The chains of all the items of one artifact, from the interview to the backlog, in one
    answer; without `depth` a chain goes to its end."""
    return await traceability_reads.artifact_trace(
        db, artifact_id, direction=direction, depth=depth
    )


@router.get("/artifacts/{artifact_id}/items", dependencies=[OwnsArtifact])
async def list_artifact_items(
    artifact_id: UUID,
    db: deps.DbSession,
    *,
    kind: Annotated[str | None, Query()] = None,
    review_status: Annotated[str | None, Query()] = None,
    parent_item_id: Annotated[UUID | None, Query()] = None,
    shape: Annotated[Literal["flat", "tree"], Query()] = "flat",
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
    if shape == "tree":  # noqa: PLR2004 - older than the rule
        return Page(items=views.nested_outline(items), next_cursor=next_cursor)
    return Page(items=items, next_cursor=next_cursor)


@router.get("/artifacts/{artifact_id}", dependencies=[OwnsArtifact])
async def get_artifact(
    artifact_id: UUID,
    db: deps.DbSession,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> schemas.Artifact:
    """One artifact; `?version=` reads any stored version."""
    return await service.get_artifact(db, artifact_id, version)


@router.get("/items/{item_id}")
async def get_item(
    item_id: UUID,
    item: OwnedItemOrDeleted,
    db: deps.DbSession,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> schemas.Item:
    """One item; `?version=` reads any stored version, also of a deleted item."""
    if version is None and item.deleted_at is not None:
        raise not_found(messages.ITEM_NOT_FOUND)
    return await service.get_item(db, item_id, version)


@router.get("/artifact-kinds")
async def list_artifact_kinds() -> Any:  # noqa: ANN401 - older than the rule
    """The kinds of artifacts and items of the workflow definition, with their content schemas."""
    return kind_schemas.artifact_kinds_response(latest_definition())


@router.get("/content-schemas/{kind}/{schema_version}")
@raises(ErrorCode.NOT_FOUND)
async def get_content_schema(
    kind: str,
    schema_version: int,
) -> JSONResponse:
    """The content schema of one artifact kind or item kind at one version: to show a document
    stored with an older version. It never changes, so it can be cached for ever."""
    schema = kind_schemas.content_schema_at(latest_definition(), kind, schema_version)
    return JSONResponse(content=schema, headers={"Cache-Control": deps.KEPT_FOREVER})
