"""The shapes of the trace links, of the chains of an item and of the traceability views."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType


class TraceLink(BaseModel):
    """One current trace link (API.md traceability)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source_item_id: str
    target_item_id: str
    link_type: LinkType
    target_version: int
    source_quote: str | None
    target_quote: str | None
    note: str | None


class TraceItem(BaseModel):
    """An item that a chain reaches."""

    model_config = ConfigDict(extra="forbid")

    id: str
    artifact_id: str
    key: str
    kind: ItemKind
    version: int
    review_status: ReviewStatus
    content: Mapping[str, object]


class Trace(BaseModel):
    """The chains of an item or an artifact: the items found and the links between them."""

    model_config = ConfigDict(extra="forbid")

    items: list[TraceItem]
    links: list[TraceLink]


class ItemSummary(BaseModel):
    """An item as a cell or a list of the traceability views shows it."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    key: str
    kind: ItemKind
    title: str


class MatrixColumn(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    kinds: list[str]


class MatrixRow(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    cells: dict[str, list[ItemSummary]]


class Matrix(BaseModel):
    """Rows of `derived_from` chains; the columns come from the workflow definition."""

    model_config = ConfigDict(extra="forbid")

    columns: list[MatrixColumn]
    rows: list[MatrixRow]


class ChangedTarget(BaseModel):
    """A target of a link that changed after the link was made."""

    model_config = ConfigDict(extra="forbid")

    target: ItemSummary
    link_type: LinkType
    made_from_version: int
    current_version: int


class CoverageItem(ItemSummary):  # noqa: D101 - older than the rule
    changed_targets: list[ChangedTarget] | None = None


class CoverageGap(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    description: str
    items: list[CoverageItem]


class Coverage(BaseModel):
    """The items that need attention, one list for each reason."""

    model_config = ConfigDict(extra="forbid")

    gaps: list[CoverageGap]
