"""The items of an artifact as they count now."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from khoailanggraph.modules.workflow.requirements_engineering.ports import (
        ArtifactRecord,
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind

SUPERSEDED = "superseded"


def all_items(entries: EntryReader, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact, the superseded ones too; none when there is no artifact."""
    return [] if record is None else list(entries.read_items(str(record["artifact_id"])))


def without_superseded(items: Iterable[ItemRecord]) -> list[ItemRecord]:
    """The items that no other item replaced."""
    return [item for item in items if item["review_status"] != SUPERSEDED]


def live_items(entries: EntryReader, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact without the superseded history.

    A superseded item is what a requirement used to say: judging it, or writing it again, would
    work on a row no reader of the present document sees.
    """
    return without_superseded(all_items(entries, record))


def of_kind(items: Iterable[ItemRecord], kind: ItemKind) -> list[ItemRecord]:
    """The items of one kind."""
    return [item for item in items if item["kind"] == kind]


def project_items(
    entries: EntryReader, project_id: str, artifact: ArtifactKind, kind: ItemKind
) -> list[ItemRecord]:
    """The items of one kind that the artifact of the project holds now, in outline order: what a
    step reads in place of a list kept from an earlier step, which an edit since has made old."""
    return of_kind(live_items(entries, entries.read_artifact(project_id, artifact)), kind)
