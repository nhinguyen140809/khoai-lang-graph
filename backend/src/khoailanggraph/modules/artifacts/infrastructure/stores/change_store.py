"""Saves a change set: its rows, their revisions and the events that tell the client of them.

Everything is written in the transaction of the caller, who commits it. The rules were checked when
each change was made; only what somebody else may have changed since then is checked again here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol, assert_never

from sqlalchemy import select

from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ArtifactApproved,
    ArtifactChanged,
    ArtifactCreated,
    ItemAdded,
    ItemChanged,
    ItemDeleted,
    ItemMoved,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.kinds.keys import SchemaItemKeys
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure import origin_columns as origins
from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import (
    SqlEntryLookup,
    SqlKeyNumbers,
)
from khoailanggraph.modules.artifacts.infrastructure.stores.revisions import (
    bump_artifact,
    item_revision_row,
    write_artifact_revision,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
)
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.application.ports import (
        TraceLinkStore,
        WorkflowDocuments,
    )
    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.modules.artifacts.domain.origin import Origin
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId

# The reasons that the revisions of these changes carry.

type ChangeEvent = Literal[RunEventType.ARTIFACT_CREATED, RunEventType.ARTIFACT_DELTA]


class ChangeJournal(Protocol):
    """Who makes the changes, and who is told of them when they are saved."""

    def origin(self, *, by_user: bool = False) -> Origin:
        """Who a change is credited to; `by_user` when it follows a decision of the user."""

    def tell(self, event: ChangeEvent, data: dict[str, object]) -> None:
        """Tell the client of one change."""

    def wrote_artifact(self, artifact_id: ArtifactId) -> None:
        """An artifact was created or changed."""

    def wrote_item(self, item_id: ItemId) -> None:
        """An item was added."""


class ArtifactUnitOfWork:
    """The changes of the artifacts over one synchronous session: the entries that a change set
    reads, the rules of the workflow that it checks, and the save of its changes with their trace
    links, all in the transaction of the session, which the owner of the session commits."""

    def __init__(
        self,
        session: Session,
        link_store: TraceLinkStore,
        workflow_documents: WorkflowDocuments,
    ) -> None:
        self.session = session
        self.workflow_documents = workflow_documents
        self._link_store = link_store

    @property
    def entries(self) -> SqlEntryLookup:
        """The saved entries and trace links of the projects, as the session reads them."""
        return SqlEntryLookup(self.session, self._link_store)

    def change_set(self) -> ChangeSet:
        """An empty change set over the saved entries, under the rules of the workflow."""
        return ChangeSet(
            self.entries,
            self.workflow_documents.rules(),
            SchemaItemKeys(SqlKeyNumbers(self.session)),
            new_id,
        )

    def save(self, changes: ChangeSet, journal: ChangeJournal) -> None:
        """Write the changes in their order, and empty the change set; the trace links go through
        the store of the links on the same session, in the same transaction."""
        saver = _Saver(self.session, self._link_store, journal)
        saver.check_versions(changes.changes)
        for change in changes.changes:
            saver.save(change)
        changes.clear()


class _Saver:
    """Writes one change at a time."""

    def __init__(
        self, session: Session, link_store: TraceLinkStore, journal: ChangeJournal
    ) -> None:
        self._session = session
        self._link_store = link_store
        self._journal = journal

    def check_versions(self, changes: Sequence[Change]) -> None:
        """Hold every item that a change expects at a version, and check that it is still there,
        before anything is written: a change of this set may give it its next version first. An
        item that is not saved yet is new in this set."""
        expected = {
            change.item_id: change.expected_version
            for change in changes
            if isinstance(change, ItemChanged | ItemMoved | ItemSuperseded)
            and change.expected_version is not None
        } | {
            change.item.id: change.expected_version
            for change in changes
            if isinstance(change, ItemDeleted) and change.expected_version is not None
        }
        for item_id, version in expected.items():
            row = self._session.get(
                ArtifactItemRow, item_id, populate_existing=True, with_for_update=True
            )
            if row is not None and row.version != version:
                raise StaleItemError(row.key, row.version, version)

    def save(self, change: Change) -> None:
        """Write one change of the set; every kind of change has its own way."""
        match change:
            case ArtifactCreated():
                self._save_artifact_created(change)
            case ArtifactChanged():
                self._save_artifact_changed(change)
            case ArtifactApproved():
                self._save_artifact_approved(change)
            case ItemAdded():
                self._save_item_added(change)
            case ItemChanged():
                self._save_item_changed(change)
            case ItemMoved():
                self._save_item_moved(change)
            case ItemSuperseded():
                self._save_item_superseded(change)
            case ItemDeleted():
                self._save_item_deleted(change)
            case LinkAdded():
                self._save_link_added(change)
            case unknown:
                assert_never(unknown)

    def _save_artifact_created(self, change: ArtifactCreated) -> None:
        new, by = change.artifact, self._journal.origin()
        row = ArtifactRow(
            id=new.id,
            project_id=new.project_id,
            kind=new.kind,
            title=new.title,
            summary=new.summary,
            content_json=json_bytes(new.content),
            subject_item_id=new.subject_id,
        )
        origins.write(row, origins.OriginColumns.CREATED, by)
        origins.write(row, origins.OriginColumns.UPDATED, by)
        self._session.add(row)
        self._session.flush()
        write_artifact_revision(self._session, row, ChangeReason.GENERATED, by)
        self._journal.wrote_artifact(row.id)
        self._journal.tell(
            RunEventType.ARTIFACT_CREATED,
            {
                "artifact_id": str(row.id),
                "name": row.title,
                "version": row.version,
                "kind": row.kind,
            },
        )

    def _save_artifact_changed(self, change: ArtifactChanged) -> None:
        row = self._artifact(change.artifact_id)
        changed: dict[str, object] = {}
        if change.content is not None:
            row.content_json = json_bytes({**read_object(row.content_json), **change.content})
            changed |= change.content
        if change.summary is not None:
            row.summary = change.summary
            changed["summary"] = change.summary
        bump_artifact(self._session, row, ChangeReason.GENERATED, self._journal.origin())
        self._journal.wrote_artifact(row.id)
        self._tell(row, "artifact_updated", delta=changed)

    def _save_artifact_approved(self, change: ArtifactApproved) -> None:
        row, by = self._artifact(change.artifact_id), self._journal.origin(by_user=True)
        drafts = select(ArtifactItemRow).where(
            ArtifactItemRow.artifact_id == row.id,
            ArtifactItemRow.review_status == ReviewStatus.DRAFT,
            ArtifactItemRow.deleted_at.is_(None),
        )
        for item in self._session.scalars(drafts):
            item.review_status = ReviewStatus.APPROVED
            self._write_item(item, ChangeReason.REVIEWED, by)
            self._links_follow(item)
        if row.review_status == ReviewStatus.DRAFT:
            row.review_status = ReviewStatus.APPROVED
        bump_artifact(self._session, row, ChangeReason.REVIEWED, by)
        self._journal.wrote_artifact(row.id)

    def _save_item_added(self, change: ItemAdded) -> None:
        new, by = change.item, self._journal.origin()
        artifact = self._artifact(new.artifact_id)
        row = ArtifactItemRow(
            id=new.id,
            artifact_id=artifact.id,
            project_id=artifact.project_id,
            kind=new.kind,
            key=new.key,
            parent_item_id=new.parent_id,
            position=new.position,
            content_json=json_bytes(new.content),
        )
        origins.write(row, origins.OriginColumns.CREATED, by)
        origins.write(row, origins.OriginColumns.UPDATED, by)
        self._session.add(row)
        self._session.flush()
        self._session.add(item_revision_row(row, ChangeReason.GENERATED, by))
        bump_artifact(self._session, artifact, ChangeReason.GENERATED, by)
        self._journal.wrote_artifact(artifact.id)
        self._journal.wrote_item(row.id)
        self._tell(artifact, "item_created", item=row)

    def _save_item_changed(self, change: ItemChanged) -> None:
        row = self._item(change.item_id)
        row.content_json = json_bytes({**read_object(row.content_json), **change.content})
        self._rewrite(row, change.reason, self._journal.origin())
        self._links_follow(row)

    def _save_item_moved(self, change: ItemMoved) -> None:
        by = self._journal.origin()
        moved = self._item(change.item_id)
        artifact = self._artifact(moved.artifact_id)
        rows = [self._item(place.item_id) for place in change.placements]
        for row, place in zip(rows, change.placements, strict=True):
            row.parent_item_id = place.parent_id
            row.position = place.position
            self._write_item(row, change.reason, by)
            self._links_follow(row)
        bump_artifact(self._session, artifact, change.reason, by)
        self._journal.wrote_artifact(artifact.id)
        for row in rows:
            self._tell(artifact, "item_updated", item=row)

    def _save_item_superseded(self, change: ItemSuperseded) -> None:
        row = self._item(change.item_id)
        row.review_status = ReviewStatus.SUPERSEDED
        self._rewrite(row, ChangeReason.GENERATED, self._journal.origin())

    def _save_item_deleted(self, change: ItemDeleted) -> None:
        row = self._item(change.item.id)
        row.deleted_at = utcnow()
        by = self._journal.origin()
        self._write_item(row, ChangeReason.DELETED, by)
        artifact = self._artifact(row.artifact_id)
        bump_artifact(self._session, artifact, ChangeReason.DELETED, by)
        self._tell(artifact, "item_deleted", item=row)

    def _save_link_added(self, change: LinkAdded) -> None:
        target, by = self._item(change.link.target_id), self._journal.origin()
        self._link_store.add_link(
            change.link,
            project_id=target.project_id,
            target_version=target.version,
            run_id=by.run_id,
            step_id=by.step_id,
        )

    # - helpers -
    def _artifact(self, artifact_id: ArtifactId) -> ArtifactRow:
        return self._session.get_one(ArtifactRow, artifact_id)

    def _item(self, item_id: ItemId) -> ArtifactItemRow:
        """The item as it is saved now, kept from others until the transaction ends."""
        self._session.flush()
        return self._session.get_one(
            ArtifactItemRow, item_id, populate_existing=True, with_for_update=True
        )

    def _links_follow(self, item: ArtifactItemRow) -> None:
        """The words of the item did not change with its last version: a link that was up to date
        with the version before is up to date with this one."""
        self._link_store.follow_version(item.id, item.version)

    def _write_item(self, row: ArtifactItemRow, reason: ChangeReason, by: Origin) -> None:
        """The next version of a changed item, with its revision."""
        row.version += 1
        origins.write(row, origins.OriginColumns.UPDATED, by)
        row.updated_at = utcnow()
        self._session.flush()
        self._session.add(item_revision_row(row, reason, by))

    def _rewrite(self, row: ArtifactItemRow, reason: ChangeReason, by: Origin) -> None:
        """The next version of a changed item and of its artifact."""
        self._write_item(row, reason, by)
        artifact = self._artifact(row.artifact_id)
        bump_artifact(self._session, artifact, reason, by)
        self._tell(artifact, "item_updated", item=row)

    def _tell(
        self,
        artifact: ArtifactRow,
        change: str,
        *,
        item: ArtifactItemRow | None = None,
        delta: dict[str, object] | None = None,
    ) -> None:
        """The event of a change of an artifact or of one of its items."""
        self._journal.tell(
            RunEventType.ARTIFACT_DELTA,
            {
                "artifact_id": str(artifact.id),
                "delta": delta,
                "version": artifact.version,
                "item_id": None if item is None else str(item.id),
                "item_key": None if item is None else item.key,
                "change": change,
            },
        )


__all__ = [
    "ArtifactUnitOfWork",
    "ChangeEvent",
    "ChangeJournal",
]
