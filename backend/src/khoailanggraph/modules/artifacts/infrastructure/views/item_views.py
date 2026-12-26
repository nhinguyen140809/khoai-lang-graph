"""The artifacts and their items as the client reads them, made from their rows and outline."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure.views import schemas
from khoailanggraph.shared.database.json_bytes import read_object

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
    from khoailanggraph.modules.artifacts.infrastructure.tables import (
        ArtifactItemRow,
        ArtifactRow,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ItemId
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind


def origin_view(by: Origin) -> schemas.Origin:
    """Who made a change, as the client reads it."""
    """Who made a change, as the client reads it."""
    return schemas.Origin(
        actor=by.actor,
        agent_role=by.agent_role,
        user_id=None if by.user_id is None else str(by.user_id),
        run_id=None if by.run_id is None else str(by.run_id),
        step_id=None if by.step_id is None else str(by.step_id),
    )


def item_view(row: ArtifactItemRow, numbering: dict[ItemId, tuple[str, int]]) -> schemas.Item:  # noqa: D103 - older than the rule
    return schemas.Item(**_item_fields(row, numbering))


def outline_item_view(  # noqa: D103 - older than the rule
    row: ArtifactItemRow, numbering: dict[ItemId, tuple[str, int]]
) -> schemas.OutlineItem:
    return schemas.OutlineItem(
        **_item_fields(row, numbering), depth=numbering.get(row.id, ("1", 1))[1]
    )


class _ItemFields(TypedDict):
    """The fields that an item and an item of an outline share."""

    id: str
    artifact_id: str
    project_id: str
    key: str
    kind: ItemKind
    parent_item_id: str | None
    position: int
    outline_number: str
    schema_version: int
    version: int
    review_status: ReviewStatus
    created_by: schemas.Origin
    updated_by: schemas.Origin
    created_at: datetime
    updated_at: datetime
    content: Mapping[str, object]


def _item_fields(row: ArtifactItemRow, numbering: dict[ItemId, tuple[str, int]]) -> _ItemFields:
    return {
        "id": str(row.id),
        "artifact_id": str(row.artifact_id),
        "project_id": str(row.project_id),
        "key": row.key,
        "kind": row.kind,
        "parent_item_id": None if row.parent_item_id is None else str(row.parent_item_id),
        "position": row.position,
        "outline_number": numbering.get(row.id, (str(row.position), 1))[0],
        "schema_version": row.schema_version,
        "version": row.version,
        "review_status": row.review_status,
        "created_by": origin_view(origins.read(row, origins.OriginColumns.CREATED)),
        "updated_by": origin_view(origins.read(row, origins.OriginColumns.UPDATED)),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "content": read_object(row.content_json),
    }


def nested_outline(items: list[schemas.OutlineItem]) -> list[schemas.NestedOutlineItem]:
    """The outline items as a forest: each item holds the items whose parent it is."""
    nodes = {item.id: schemas.NestedOutlineItem(**item.model_dump(), children=[]) for item in items}
    roots: list[schemas.NestedOutlineItem] = []
    for item in items:
        node = nodes[item.id]
        parent = nodes.get(item.parent_item_id) if item.parent_item_id is not None else None
        (parent.children if parent is not None else roots).append(node)
    return roots


def artifact_view(row: ArtifactRow, item_count: int) -> schemas.Artifact:
    """The artifact row as the client reads it."""
    return schemas.Artifact(
        id=str(row.id),
        kind=row.kind,
        project_id=str(row.project_id),
        title=row.title,
        summary=row.summary,
        schema_version=row.schema_version,
        content=read_object(row.content_json),
        subject_item_id=None if row.subject_item_id is None else str(row.subject_item_id),
        version=row.version,
        review_status=row.review_status,
        item_count=item_count,
        created_by=origin_view(origins.read(row, origins.OriginColumns.CREATED)),
        updated_by=origin_view(origins.read(row, origins.OriginColumns.UPDATED)),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def matches(item: schemas.Item, query: str) -> bool:
    """Mock parity: substring on key or stringify of content (case-insensitive)."""
    lowered = query.lower()
    if lowered in item.key.lower():
        return True
    return lowered in json.dumps(item.content, ensure_ascii=False).lower()
