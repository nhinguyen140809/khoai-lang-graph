"""The `ArtifactSink` of a run: what a node writes stays in a change set until its step ends."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.agents.requirements_engineering.ports import (
    ArtifactRecord,
    ItemRecord,
    LinkRecord,
)
from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, ItemRef
from khoailanggraph.domain.entries import ArtifactKind, ItemKind, LinkEntry, LinkType

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.domain.change_set import ChangeSet
    from khoailanggraph.domain.entries import ArtifactEntry, ItemEntry


class StepJournal(Protocol):
    """Where a step says who works in it and what it does, while it runs."""

    def begin_node(self, agent_role: str | None) -> None:
        """The node about to run, by its agent role (none for a node that is no agent)."""

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """Short notes to the user, sent at once."""


class StepArtifactSink:  # noqa: PLR0904 - one method for each of the interface
    """The artifacts as the nodes of a run read and write them.

    A node reads what is saved together with what its step wrote so far. Whoever runs the step
    saves `changes` and posts `reports` when the step succeeded, or calls `discard`."""

    def __init__(self, changes: ChangeSet, journal: StepJournal) -> None:
        self.changes = changes
        self.reports: list[str] = []
        self._journal = journal

    def discard(self) -> None:
        """Forget what the step wrote and reported."""
        self.changes.clear()
        self.reports.clear()

    def begin_node(self, agent_role: str | None) -> None:
        """The node about to run, by its agent role (none for a node that is no agent)."""
        self._journal.begin_node(agent_role)

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """Short notes to the user, sent at once."""
        self._journal.add_notes(notes)

    def add_report(self, content: str) -> None:
        """The report of the node, posted when the step has succeeded."""
        self.reports.append(content)

    # - artifacts -
    def create_artifact(  # noqa: PLR0913 - the fields of an artifact
        self,
        project_id: str,
        kind: str,
        *,
        title: str,
        content: dict[str, object],
        summary: str | None = None,
        subject_id: str | None = None,
    ) -> ArtifactRef:
        """A new artifact of `kind`."""
        return _artifact_ref(
            self.changes.create_artifact(
                project_id,
                ArtifactKind(kind),
                title=title,
                content=content,
                summary=summary,
                subject_id=subject_id,
            )
        )

    def read_artifact(
        self, project_id: str, kind: str, *, subject_id: str | None = None
    ) -> ArtifactRecord | None:
        """The newest artifact of `kind`, about the given subject if any."""
        artifact = self.changes.entries.newest_artifact(project_id, ArtifactKind(kind), subject_id)
        if artifact is None:
            return None
        return ArtifactRecord(
            artifact_id=artifact.id,
            kind=artifact.kind,
            title=artifact.title,
            version=artifact.version,
            review_status=artifact.review_status,
            content=dict(artifact.content),
            items=self.read_items(artifact.id),
        )

    def update_artifact_content(self, artifact_id: str, content: dict[str, object]) -> ArtifactRef:
        """Give some content fields of an artifact new values."""
        return _artifact_ref(self.changes.change_artifact(artifact_id, content))

    def set_artifact_summary(self, artifact_id: str, summary: str) -> ArtifactRef:
        """The short overview shown at the top of an artifact."""
        return _artifact_ref(self.changes.summarize_artifact(artifact_id, summary))

    def approve_artifact(self, artifact_id: str) -> ArtifactRef:
        """Approve an artifact and its draft items."""
        return _artifact_ref(self.changes.approve_artifact(artifact_id))

    # - items -
    def read_item(self, item_id: str) -> ItemRecord:
        """One item at its current version."""
        return self._record_of(self.changes.entries.item(item_id))

    def read_items(self, artifact_id: str) -> list[ItemRecord]:
        """The items of one artifact."""
        return [self._record_of(item) for item in self.changes.entries.items_of(artifact_id)]

    def add_item(  # noqa: PLR0913 - the arguments of the interface
        self,
        artifact_id: str,
        kind: str,
        content: dict[str, object],
        *,
        ref: str | None = None,  # noqa: ARG002 - the caller keeps the names it gives
        subject_id: str | None = None,  # noqa: ARG002 - only an artifact has a subject
        parent_id: str | None = None,
        in_place_of: str | None = None,
    ) -> ItemRef:
        """A new item inside an artifact, last under its parent or where another item stands."""
        position = None
        if in_place_of is not None:
            replaced = self.changes.entries.item(in_place_of)
            parent_id, position = replaced.parent_id, replaced.position
        return _item_ref(
            self.changes.add_item(artifact_id, ItemKind(kind), content, parent_id, position)
        )

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, object],
        *,
        reason: str,
        expected_version: int | None = None,
    ) -> ItemRef:
        """Give lifecycle fields of an item new values."""
        return _item_ref(
            self.changes.change_item(
                item_id, content, reason=reason, expected_version=expected_version
            )
        )

    def rewrite_item(
        self,
        item_id: str,
        content: dict[str, object],
        *,
        reason: str,
        expected_version: int | None = None,
    ) -> ItemRef:
        """The item that says `content` in place of an item."""
        return _item_ref(
            self.changes.rewrite_item(
                item_id, content, reason=reason, expected_version=expected_version
            )
        )

    def mark_item_superseded(self, item_id: str) -> ItemRef:
        """Drop an item that nothing takes the place of."""
        return _item_ref(self.changes.supersede_item(item_id))

    def add_link(  # noqa: PLR0913 - the fields of a link
        self,
        *,
        source_id: str,
        target_id: str,
        link_type: str,
        source_quote: str | None = None,
        target_quote: str | None = None,
        note: str | None = None,
    ) -> None:
        """One trace link, in place of the one that it repeats, if any."""
        self.changes.add_link(
            LinkEntry(LinkType(link_type), source_id, target_id, source_quote, target_quote, note)
        )

    def _record_of(self, item: ItemEntry) -> ItemRecord:
        by_type: dict[str, LinkRecord] = {}
        for link in self.changes.entries.links_from(item.id):
            target = self.changes.entries.find_item(link.target_id)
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
            item_id=item.id,
            kind=item.kind,
            key=item.key,
            version=item.version,
            review_status=item.review_status,
            content=dict(item.content),
            links=list(by_type.values()),
        )


def _artifact_ref(artifact: ArtifactEntry) -> ArtifactRef:
    return ArtifactRef(
        artifact_id=artifact.id, kind=artifact.kind, title=artifact.title, version=artifact.version
    )


def _item_ref(item: ItemEntry) -> ItemRef:
    return ItemRef(item_id=item.id, kind=item.kind, key=item.key, version=item.version)


__all__ = ["StepArtifactSink", "StepJournal"]
