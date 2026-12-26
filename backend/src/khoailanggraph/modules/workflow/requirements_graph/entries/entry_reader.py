"""The entries of a project as the nodes of a run read them: what is saved, with the changes of the
step that runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    ArtifactRef,
    EntryReader,
    ItemRecord,
    LinkRecord,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import ANY_KIND
from khoailanggraph.shared.kernel.aggregate_ids import (
    ArtifactId,
    parse_artifact_id,
    parse_item_id,
    parse_project_id,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup
    from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import (
        EntryAccess,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


class StagedEntryReader(EntryReader):
    """Reads the entries as the changes of the step leave them, of the kinds the step may read."""

    def __init__(self, entries: StagedEntryLookup, access: EntryAccess = ANY_KIND) -> None:
        self._entries = entries
        self._access = access

    def read_artifact(
        self, project_id: str, kind: ArtifactKind, *, subject_id: str | None = None
    ) -> ArtifactRecord | None:
        """The newest artifact of `kind`, about the given subject if any."""
        self._access.check_read(kind)
        artifact = self._entries.newest_artifact(
            parse_project_id(project_id),
            kind,
            None if subject_id is None else parse_item_id(subject_id),
        )
        if artifact is None:
            return None
        return ArtifactRecord(
            artifact_id=str(artifact.id),
            kind=artifact.kind,
            title=artifact.title,
            version=artifact.version,
            review_status=artifact.review_status,
            content=dict(artifact.content),
            items=self._items_of(artifact.id),
        )

    def read_artifact_refs(self, project_id: str, kind: ArtifactKind) -> list[ArtifactRef]:
        """The references to every artifact of `kind`, the oldest first."""
        self._access.check_read(kind)
        return [
            ArtifactRef(
                artifact_id=str(artifact.id),
                kind=artifact.kind,
                title=artifact.title,
                version=artifact.version,
            )
            for artifact in self._entries.artifacts_of_kind(parse_project_id(project_id), kind)
        ]

    def read_item(self, item_id: str) -> ItemRecord:
        """One item at its current version."""
        item = self._entries.item(parse_item_id(item_id))
        self._access.check_read(self._entries.artifact(item.artifact_id).kind)
        return self._record_of(item)

    def read_items(self, artifact_id: str) -> list[ItemRecord]:
        """The items of one artifact."""
        return self._items_of(parse_artifact_id(artifact_id))

    def _items_of(self, artifact_id: ArtifactId) -> list[ItemRecord]:
        self._access.check_read(self._entries.artifact(artifact_id).kind)
        return [self._record_of(item) for item in self._entries.items_of(artifact_id)]

    def _record_of(self, item: ItemEntry) -> ItemRecord:
        by_type: dict[str, LinkRecord] = {}
        for link in self._entries.links_from(item.id):
            target = self._entries.find_item(link.target_id)
            if target is None:
                # A link stays when its target is deleted.
                continue
            record = by_type.setdefault(
                link.link_type, LinkRecord(link_type=link.link_type, targets=[], quotes={})
            )
            record["targets"].append(target.key)
            if link.target_quote:
                record["quotes"][target.key] = link.target_quote
        return ItemRecord(
            item_id=str(item.id),
            kind=item.kind,
            key=item.key,
            version=item.version,
            review_status=item.review_status,
            content=dict(item.content),
            links=list(by_type.values()),
        )


__all__ = ["StagedEntryReader"]
