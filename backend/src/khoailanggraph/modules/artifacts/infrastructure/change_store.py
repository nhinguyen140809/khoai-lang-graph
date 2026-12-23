"""Saves a change set: its rows, their revisions and the events that tell the client of them.

Everything is written in the transaction of the caller, who commits it. The rules were checked when
each change was made; only what somebody else may have changed since then is checked again here."""

from __future__ import annotations

from functools import singledispatchmethod
from typing import TYPE_CHECKING, Literal, Protocol

from sqlalchemy import select, update

from khoailanggraph.agents.requirements_engineering import latest_definition
from khoailanggraph.domain.change_set import ChangeSet
from khoailanggraph.domain.changes import (
    ArtifactApproved,
    ArtifactChanged,
    ArtifactCreated,
    ItemAdded,
    ItemChanged,
    ItemMoved,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.domain.entries import ItemKind
from khoailanggraph.domain.errors import StaleItemError
from khoailanggraph.domain.keys import SchemaItemKeys
from khoailanggraph.domain.rules import value_references
from khoailanggraph.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure.entry_store import (
    SqlEntryLookup,
    SqlKeyNumbers,
)
from khoailanggraph.modules.artifacts.infrastructure.revisions import (
    bump_artifact,
    item_revision_row,
    write_artifact_revision,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
    TraceLinkRow,
)
from khoailanggraph.platform import origin as origins
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.json_bytes import json_bytes, read_object

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.domain.changes import Change
    from khoailanggraph.platform.origin import Origin

# The reasons that the revisions of these changes carry.

type ChangeEvent = Literal["artifact_created", "artifact_delta"]


class ChangeJournal(Protocol):
    """Who makes the changes, and who is told of them when they are saved."""

    def origin(self, *, by_user: bool = False) -> Origin:
        """Who a change is credited to; `by_user` when it follows a decision of the user."""

    def tell(self, event: ChangeEvent, data: dict[str, object]) -> None:
        """Tell the client of one change."""

    def wrote_artifact(self, artifact_id: str) -> None:
        """An artifact was created or changed."""

    def wrote_item(self, item_id: str) -> None:
        """An item was added."""


class EditJournal(ChangeJournal):
    """The changes that a user makes in a document: credited to the user, told to nobody."""

    def __init__(self, by: Origin) -> None:
        self._by = by

    def origin(self, *, by_user: bool = False) -> Origin:  # noqa: ARG002 - always the user
        """The user."""
        return self._by

    def tell(self, event: ChangeEvent, data: dict[str, object]) -> None:
        """The user sees the change in the answer of the request."""

    def wrote_artifact(self, artifact_id: str) -> None:
        """No report refers to it."""

    def wrote_item(self, item_id: str) -> None:
        """No report refers to it."""


def change_set_of(session: Session) -> ChangeSet:
    """An empty change set over the entries that the session reads."""
    keys = SchemaItemKeys(SqlKeyNumbers(session))
    return ChangeSet(
        SqlEntryLookup(session), latest_definition().documents.rules(), keys, lambda: str(new_id())
    )


def offered_values(session: Session, item: ArtifactItemRow) -> dict[str, list[str]]:
    """The values that the project offers to the fields of an item, by where they come from."""
    references = value_references(ItemKind(item.kind))
    return change_set_of(session).entries.offered_values(str(item.project_id), references)


def save_changes(session: Session, changes: ChangeSet, journal: ChangeJournal) -> None:
    """Write the changes in their order, and empty the change set."""
    saver = _Saver(session, journal)
    saver.check_versions(changes.changes)
    for change in changes.changes:
        saver.save(change)
    changes.clear()


class _Saver:
    """Writes one change at a time."""

    def __init__(self, session: Session, journal: ChangeJournal) -> None:
        self._session = session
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
        }
        for item_id, version in expected.items():
            row = self._session.get(
                ArtifactItemRow, UUID(item_id), populate_existing=True, with_for_update=True
            )
            if row is not None and row.version != version:
                raise StaleItemError(row.key, row.version, version)

    @singledispatchmethod
    def save(self, change: Change) -> None:  # noqa: PLR6301 - the kinds of change need `self`
        msg = f"no way to save {change!r}"
        raise TypeError(msg)

    @save.register
    def _(self, change: ArtifactCreated) -> None:
        new, by = change.artifact, self._journal.origin()
        row = ArtifactRow(
            id=UUID(new.id),
            project_id=UUID(new.project_id),
            kind=new.kind,
            title=new.title,
            summary=new.summary,
            content_json=json_bytes(new.content),
            subject_item_id=None if new.subject_id is None else UUID(new.subject_id),
        )
        origins.write(row, "created", by)
        origins.write(row, "updated", by)
        self._session.add(row)
        self._session.flush()
        write_artifact_revision(self._session, row, ChangeReason.GENERATED, by)
        self._journal.wrote_artifact(str(row.id))
        self._journal.tell(
            "artifact_created",
            {
                "artifact_id": str(row.id),
                "name": row.title,
                "version": row.version,
                "kind": row.kind,
            },
        )

    @save.register
    def _(self, change: ArtifactChanged) -> None:
        row = self._artifact(change.artifact_id)
        changed: dict[str, object] = {}
        if change.content is not None:
            row.content_json = json_bytes({**read_object(row.content_json), **change.content})
            changed |= change.content
        if change.summary is not None:
            row.summary = change.summary
            changed["summary"] = change.summary
        bump_artifact(self._session, row, ChangeReason.GENERATED, self._journal.origin())
        self._journal.wrote_artifact(str(row.id))
        self._tell(row, "artifact_updated", delta=changed)

    @save.register
    def _(self, change: ArtifactApproved) -> None:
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
        self._journal.wrote_artifact(str(row.id))

    @save.register
    def _(self, change: ItemAdded) -> None:
        new, by = change.item, self._journal.origin()
        artifact = self._artifact(new.artifact_id)
        row = ArtifactItemRow(
            id=UUID(new.id),
            artifact_id=artifact.id,
            project_id=artifact.project_id,
            kind=new.kind,
            key=new.key,
            parent_item_id=None if new.parent_id is None else UUID(new.parent_id),
            position=new.position,
            content_json=json_bytes(new.content),
        )
        origins.write(row, "created", by)
        origins.write(row, "updated", by)
        self._session.add(row)
        self._session.flush()
        self._session.add(item_revision_row(row, ChangeReason.GENERATED, by))
        bump_artifact(self._session, artifact, ChangeReason.GENERATED, by)
        self._journal.wrote_artifact(str(artifact.id))
        self._journal.wrote_item(str(row.id))
        self._tell(artifact, "item_created", item=row)

    @save.register
    def _(self, change: ItemChanged) -> None:
        row = self._item(change.item_id)
        row.content_json = json_bytes({**read_object(row.content_json), **change.content})
        self._rewrite(row, change.reason, self._journal.origin())
        self._links_follow(row)

    @save.register
    def _(self, change: ItemMoved) -> None:
        by = self._journal.origin()
        moved = self._item(change.item_id)
        artifact = self._artifact(str(moved.artifact_id))
        rows = [self._item(place.item_id) for place in change.placements]
        for row, place in zip(rows, change.placements, strict=True):
            row.parent_item_id = None if place.parent_id is None else UUID(place.parent_id)
            row.position = place.position
            self._write_item(row, change.reason, by)
            self._links_follow(row)
        bump_artifact(self._session, artifact, change.reason, by)
        self._journal.wrote_artifact(str(artifact.id))
        for row in rows:
            self._tell(artifact, "item_updated", item=row)

    @save.register
    def _(self, change: ItemSuperseded) -> None:
        row = self._item(change.item_id)
        row.review_status = ReviewStatus.SUPERSEDED
        self._rewrite(row, ChangeReason.GENERATED, self._journal.origin())

    @save.register
    def _(self, change: LinkAdded) -> None:
        link, target = change.link, self._item(change.link.target_id)
        by = self._journal.origin()
        same = (
            TraceLinkRow.source_item_id == UUID(link.source_id),
            TraceLinkRow.target_item_id == target.id,
            TraceLinkRow.link_type == link.link_type,
            TraceLinkRow.deleted_at.is_(None),
        )
        self._session.execute(
            update(TraceLinkRow)
            .where(*same)
            .values(deleted_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        self._session.add(
            TraceLinkRow(
                id=new_id(),
                project_id=target.project_id,
                link_type=link.link_type,
                source_item_id=UUID(link.source_id),
                target_item_id=target.id,
                target_version=target.version,
                source_quote=link.source_quote,
                target_quote=link.target_quote,
                note=link.note,
                created_by_run_id=by.run_id,
                created_by_step_id=by.step_id,
            )
        )
        self._session.flush()

    # - helpers -
    def _artifact(self, artifact_id: str) -> ArtifactRow:
        return self._session.get_one(ArtifactRow, UUID(artifact_id))

    def _item(self, item_id: str) -> ArtifactItemRow:
        """The item as it is saved now, kept from others until the transaction ends."""
        self._session.flush()
        return self._session.get_one(
            ArtifactItemRow, UUID(item_id), populate_existing=True, with_for_update=True
        )

    def _links_follow(self, item: ArtifactItemRow) -> None:
        """The words of the item did not change with its last version: a link that was up to date
        with the version before is up to date with this one."""
        self._session.execute(
            update(TraceLinkRow)
            .where(
                TraceLinkRow.target_item_id == item.id,
                TraceLinkRow.target_version == item.version - 1,
                TraceLinkRow.deleted_at.is_(None),
            )
            .values(target_version=item.version)
            .execution_options(synchronize_session=False)
        )

    def _write_item(self, row: ArtifactItemRow, reason: ChangeReason, by: Origin) -> None:
        """The next version of a changed item, with its revision."""
        row.version += 1
        origins.write(row, "updated", by)
        row.updated_at = utcnow()
        self._session.flush()
        self._session.add(item_revision_row(row, reason, by))

    def _rewrite(self, row: ArtifactItemRow, reason: ChangeReason, by: Origin) -> None:
        """The next version of a changed item and of its artifact."""
        self._write_item(row, reason, by)
        artifact = self._artifact(str(row.artifact_id))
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
            "artifact_delta",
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
    "ChangeEvent",
    "ChangeJournal",
    "EditJournal",
    "change_set_of",
    "offered_values",
    "save_changes",
]
