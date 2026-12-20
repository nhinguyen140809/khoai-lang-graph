"""The items of an artifact as they count now."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable

    from khoailanggraph.agents.requirements_engineering.ports import (
        ArtifactRecord,
        ArtifactSink,
        ItemRecord,
    )

ReadKind = Literal[
    "source_document",
    "stakeholder_observation",
    "persona",
    "analyzed_requirement",
    "ambiguity_issue",
    "conflict",
    "spec_requirement",
    "backlog_item",
]
SUPERSEDED = "superseded"


def all_items(sink: ArtifactSink, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact, the superseded ones too; none when there is no artifact."""
    return [] if record is None else list(sink.read_items(str(record["artifact_id"])))


def without_superseded(items: Iterable[ItemRecord]) -> list[ItemRecord]:
    """The items that no other item replaced."""
    return [item for item in items if item["review_status"] != SUPERSEDED]


def live_items(sink: ArtifactSink, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact without the superseded history.

    A superseded item is what a requirement used to say: judging it, or writing it again, would
    work on a row no reader of the present document sees.
    """
    return without_superseded(all_items(sink, record))


def of_kind(items: Iterable[ItemRecord], kind: ReadKind) -> list[ItemRecord]:
    """The items of one kind."""
    return [item for item in items if item["kind"] == kind]
