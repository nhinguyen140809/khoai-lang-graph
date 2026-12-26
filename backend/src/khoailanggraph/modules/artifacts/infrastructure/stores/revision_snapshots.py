"""What a revision keeps of an artifact or an item, as it is written to its row and read back.

A revision written before a field was kept has no value for it, so every field may be missing.
"""

from __future__ import annotations

from typing import TypedDict

from pydantic import JsonValue, TypeAdapter

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus  # noqa: TC001 - pydantic reads the annotations of a TypedDict at run time
from khoailanggraph.shared.database.json_bytes import read_list, read_object


class ItemSnapshot(TypedDict, total=False):
    """An item at one version: its content, its place, its review status and whether it was
    deleted."""

    content: dict[str, JsonValue]
    position: int
    parent_item_id: str | None
    review_status: ReviewStatus
    deleted: bool


class ArtifactSnapshot(TypedDict, total=False):
    """An artifact at one version, without its items."""

    title: str
    summary: str | None
    content: dict[str, JsonValue]
    review_status: ReviewStatus


class ItemVersion(TypedDict):
    """An item of an artifact at one version of the artifact, in outline order."""

    item_id: str
    version: int


_ITEM_SNAPSHOT = TypeAdapter(ItemSnapshot)
_ARTIFACT_SNAPSHOT = TypeAdapter(ArtifactSnapshot)
_ITEM_VERSIONS = TypeAdapter(list[ItemVersion])


def item_snapshot(column: bytes | None) -> ItemSnapshot:
    """The item that a revision row keeps."""
    return _ITEM_SNAPSHOT.validate_python(read_object(column))


def artifact_snapshot(column: bytes | None) -> ArtifactSnapshot:
    """The artifact that a revision row keeps."""
    return _ARTIFACT_SNAPSHOT.validate_python(read_object(column))


def item_versions(column: bytes | None) -> list[ItemVersion]:
    """The versions of the items that an artifact revision row keeps, in outline order."""
    return _ITEM_VERSIONS.validate_python(read_list(column))
