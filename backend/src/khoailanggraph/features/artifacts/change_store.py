"""Saves a change set: its rows, their revisions and the events that tell the client of them.

Everything is written in the transaction of the caller, who commits it. The rules were checked when
each change was made; only what somebody else may have changed since then is checked again here."""

from __future__ import annotations

from functools import singledispatchmethod
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update

from khoailanggraph.agents.requirements_engineering import definition_rules
from khoailanggraph.domain.change_set import (
    ArtifactApproved,
    ArtifactChanged,
    ArtifactCreated,
    ChangeSet,
    ItemAdded,
    ItemChanged,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.domain.errors import StaleItemError
from khoailanggraph.domain.statuses import ReviewStatus
from khoailanggraph.features.artifacts.entry_store import SqlEntryLookup, SqlKeyNumbers
from khoailanggraph.features.artifacts.models import ArtifactItemRow, ArtifactRow, TraceLinkRow
from khoailanggraph.features.artifacts.service import (
    bump_artifact,
    item_revision_row,
    write_artifact_revision,
)
from khoailanggraph.platform import origin as origins
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.json_bytes import json_bytes, read_object
from khoailanggraph.platform.numbering import next_number

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from khoailanggraph.domain.change_set import Change
    from khoailanggraph.features.artifacts.service import RunJournal
    from khoailanggraph.platform.origin import Origin

# The reasons that the revisions of these changes carry.
GENERATED = "generated"
REVIEWED = "reviewed"


def change_set_of(session: Session) -> ChangeSet:
    """An empty change set over the entries that the session reads."""
    return ChangeSet(
        SqlEntryLookup(session), definition_rules(), SqlKeyNumbers(session), lambda: str(new_id())
    )


def save_changes(changes: ChangeSet, journal: RunJournal) -> None:
    """Write the changes in their order, and empty the change set."""
    saver = _Saver(journal)
    for change in changes.changes:
        saver.save(change)
    changes.clear()


class _Saver:
    """Writes one change at a time through the session of the journal."""

    def __init__(self, journal: RunJournal) -> None:
        self._journal = journal
        self._session: Session = journal.session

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
        write_artifact_revision(self._session, row, GENERATED, by)
        self._journal.wrote_artifact(row.id)
        self._journal.emit(
            "artifact_created",
            {
                "artifact_id": str(row.id),
                "name": row.title,
                "version": row.version,
                "kind": row.kind,
            },
            step_id=self._journal.step_id,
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
        bump_artifact(self._session, row, GENERATED, self._journal.origin())
        self._journal.wrote_artifact(row.id)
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
            before = item.version
            item.review_status = ReviewStatus.APPROVED
            self._write_item(item, REVIEWED, by)
            # The content did not change: a link that was up to date follows the new version.
            self._session.execute(
                update(TraceLinkRow)
                .where(
                    TraceLinkRow.target_item_id == item.id,
                    TraceLinkRow.target_version == before,
                    TraceLinkRow.deleted_at.is_(None),
                )
                .values(target_version=item.version)
                .execution_options(synchronize_session=False)
            )
        if row.review_status == ReviewStatus.DRAFT:
            row.review_status = ReviewStatus.APPROVED
        bump_artifact(self._session, row, REVIEWED, by)
        self._journal.wrote_artifact(row.id)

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
            position=self._next_position(new.artifact_id, new.parent_id),
            content_json=json_bytes(new.content),
        )
        origins.write(row, "created", by)
        origins.write(row, "updated", by)
        self._session.add(row)
        self._session.flush()
        self._session.add(item_revision_row(row, GENERATED, by))
        bump_artifact(self._session, artifact, GENERATED, by)
        self._journal.wrote_artifact(artifact.id)
        self._journal.wrote_item(row.id)
        self._tell(artifact, "item_created", item=row)

    @save.register
    def _(self, change: ItemChanged) -> None:
        row = self._item(change.item_id)
        if change.expected_version not in {None, row.version}:
            raise StaleItemError(row.key, row.version, int(change.expected_version or 0))
        row.content_json = json_bytes({**read_object(row.content_json), **change.content})
        self._rewrite(row, change.reason, self._journal.origin(by_user=change.by_user))

    @save.register
    def _(self, change: ItemSuperseded) -> None:
        row = self._item(change.item_id)
        row.review_status = ReviewStatus.SUPERSEDED
        self._rewrite(row, GENERATED, self._journal.origin())

    @save.register
    def _(self, change: LinkAdded) -> None:
        link, target = change.link, self._item(change.link.target_id)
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
                created_by_run_id=self._journal.run_id,
                created_by_step_id=self._journal.step_id,
            )
        )
        self._session.flush()

    # - helpers -
    def _artifact(self, artifact_id: str) -> ArtifactRow:
        return self._session.get_one(ArtifactRow, UUID(artifact_id))

    def _item(self, item_id: str) -> ArtifactItemRow:
        return self._session.get_one(ArtifactItemRow, UUID(item_id))

    def _next_position(self, artifact_id: str, parent_id: str | None) -> int:
        """The position after the last item under the same parent, from 1."""
        return next_number(
            self._session,
            select(func.max(ArtifactItemRow.position)).where(
                ArtifactItemRow.artifact_id == UUID(artifact_id),
                ArtifactItemRow.parent_item_id.is_(None)
                if parent_id is None
                else ArtifactItemRow.parent_item_id == UUID(parent_id),
            ),
        )

    def _write_item(self, row: ArtifactItemRow, reason: str, by: Origin) -> None:
        """The next version of a changed item, with its revision."""
        row.version += 1
        origins.write(row, "updated", by)
        row.updated_at = utcnow()
        self._session.flush()
        self._session.add(item_revision_row(row, reason, by))

    def _rewrite(self, row: ArtifactItemRow, reason: str, by: Origin) -> None:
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
        self._journal.emit(
            "artifact_delta",
            {
                "artifact_id": str(artifact.id),
                "delta": delta,
                "version": artifact.version,
                "item_id": None if item is None else str(item.id),
                "item_key": None if item is None else item.key,
                "change": change,
            },
            step_id=self._journal.step_id,
        )


__all__ = ["change_set_of", "save_changes"]
