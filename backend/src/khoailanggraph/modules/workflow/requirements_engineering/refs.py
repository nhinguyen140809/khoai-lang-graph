"""The reference that the state keeps of a record: what it is, and the version that was read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_engineering.state import ArtifactRef, ItemRef

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_engineering.ports import (
        ArtifactRecord,
        ItemRecord,
    )


def item_ref(item: ItemRecord) -> ItemRef:
    """The reference to an item."""
    return ItemRef(
        item_id=item["item_id"], kind=item["kind"], key=item["key"], version=item["version"]
    )


def artifact_ref(record: ArtifactRecord) -> ArtifactRef:
    """The reference to an artifact."""
    return ArtifactRef(
        artifact_id=record["artifact_id"],
        kind=record["kind"],
        title=record["title"],
        version=record["version"],
    )
