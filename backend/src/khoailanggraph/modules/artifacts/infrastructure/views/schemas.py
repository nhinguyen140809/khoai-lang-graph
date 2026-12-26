"""Pydantic shapes of the items, kinds and search (§5, mock parity)."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.modules.artifacts.domain.origin import Actor
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.shared.http.responses.serialization import IsoDatetime
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


class Origin(BaseModel):
    """Who made a change: an agent (with its role, run and step) or a user."""

    model_config = ConfigDict(extra="forbid")

    actor: Actor
    agent_role: AgentRole | None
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
    kind: ItemKind
    parent_item_id: str | None
    position: int
    outline_number: str
    schema_version: int
    version: int
    review_status: ReviewStatus
    created_by: Origin
    updated_by: Origin
    created_at: IsoDatetime
    updated_at: IsoDatetime
    content: Mapping[str, object]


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
    kind: ArtifactKind
    project_id: str
    title: str
    summary: str | None
    schema_version: int
    content: Mapping[str, object]
    subject_item_id: str | None
    version: int
    review_status: ReviewStatus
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
    content: Mapping[str, object]


class ArtifactRevision(ItemRevision):
    """One version of an artifact: what its content was and who changed it."""


class RestoreBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
