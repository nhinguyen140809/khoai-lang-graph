"""Pydantic shapes of the items, kinds and search (§5, mock parity)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.domain.statuses import ChangeReason
from khoailanggraph.platform.origin import Actor
from khoailanggraph.platform.serialization import IsoDatetime


class Origin(BaseModel):
    """Who made a change: an agent (with its role, run and step) or a user."""

    model_config = ConfigDict(extra="forbid")

    actor: Actor
    agent_role: str | None
    user_id: str | None
    run_id: str | None
    step_id: str | None


class Item(BaseModel):
    """One item of an artifact (API.md items; the shape of the client's item schema)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    artifact_id: str
    project_id: str
    key: str
    kind: str
    parent_item_id: str | None
    position: int
    outline_number: str
    schema_version: int
    version: int
    review_status: str
    created_by: Origin
    updated_by: Origin
    created_at: IsoDatetime
    updated_at: IsoDatetime
    content: dict[str, Any]


class OutlineItem(Item):
    """An item in the outline of its artifact: with the depth of its outline number."""

    depth: int


class NestedOutlineItem(OutlineItem):
    """An item with the items under it (`?shape=tree`)."""

    children: list[NestedOutlineItem]


class Artifact(BaseModel):
    """One artifact instance of a project (API.md artifacts)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    project_id: str
    title: str
    summary: str | None
    schema_version: int
    content: dict[str, Any]
    subject_item_id: str | None
    version: int
    review_status: str
    item_count: int
    created_by: Origin
    updated_by: Origin
    created_at: IsoDatetime
    updated_at: IsoDatetime


class ItemRevision(BaseModel):
    """One version of an item (GET /items/{id}/revisions)."""

    model_config = ConfigDict(extra="forbid")

    version: int
    change_reason: ChangeReason
    changed_by: Origin
    created_at: IsoDatetime
    content: dict[str, Any]


class ArtifactRevision(ItemRevision):
    """One version of an artifact: what its content was and who changed it."""


class ArtifactPatch(BaseModel):
    """PATCH /artifacts/{id}: the fields to change; a field left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    summary: str | None = None
    content: dict[str, Any] | None = None
    review_status: str | None = None


class CreateItemBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    kind: str
    content: dict[str, Any]
    parent_item_id: UUID | None = None


class ReorderBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    parent_item_id: UUID | None
    ids: list[UUID]


class MoveBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    parent_item_id: UUID | None
    position: int = Field(ge=1)


class RestoreBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
