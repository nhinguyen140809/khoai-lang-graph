"""What a user changes in the documents of a project, and the rule that lets them.

The user changes an artifact, its items and the trace links of its items only while the run of the
project waits for a review that takes changes: the run is `interrupted`, and its pending interrupt
allows edits and lists the artifact. `ensure_editable` answers `409 invalid_state` otherwise.

The functions that write take a synchronous session and are called with `session.run_sync`, so
that a change of the user goes through the same helpers as the writes of the agents: a new
version of the item, its revision, a new version of the artifact and its revision.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import latest_definition
from khoailanggraph.domain import rules as domain_rules
from khoailanggraph.domain.entries import ItemKind
from khoailanggraph.domain.errors import IntegrityError, RuleName, Violation
from khoailanggraph.domain.statuses import ChangeReason, InterruptStatus, ReviewStatus
from khoailanggraph.features.artifacts import messages
from khoailanggraph.features.artifacts.change_store import EditJournal, change_set_of, save_changes
from khoailanggraph.features.artifacts.models import (
    ArtifactItemRow,
    ArtifactRevisionRow,
    ArtifactRow,
    ItemRevisionRow,
)
from khoailanggraph.features.artifacts.service import (
    bump_artifact,
    item_revision_row,
)
from khoailanggraph.features.runs.models import InterruptRow, RunRow
from khoailanggraph.platform import origin as origins
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.json_bytes import json_bytes, read_list, read_object
from khoailanggraph.shared.types.errors import (
    invalid_state,
    not_found,
    version_conflict,
)
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.platform.origin import Origin

REVIEW_STATUSES = frozenset(ReviewStatus)


def _refuse(rule: RuleName, message: str, path: str = "") -> IntegrityError:
    return IntegrityError([Violation(rule, message, path)])


# - the rule that lets a user change a document -


async def ensure_editable(session: AsyncSession, artifact: ArtifactRow) -> None:
    """The artifact takes changes only while a review that allows edits waits for the user."""
    waiting = (
        await session.scalars(
            select(InterruptRow)
            .join(RunRow, RunRow.id == InterruptRow.run_id)
            .where(
                RunRow.project_id == artifact.project_id,
                RunRow.status == RunStatus.INTERRUPTED,
                InterruptRow.status == InterruptStatus.PENDING,
                InterruptRow.allow_edits.is_(True),
            )
        )
    ).all()
    for interrupt in waiting:
        listed = read_list(interrupt.artifacts_json)
        if str(artifact.id) in {str(entry.get("artifact_id")) for entry in listed}:
            return
    raise invalid_state(messages.EDITS_NOT_OPEN)


# - reading the rows a change starts from -


def _live_artifact(session: Session, artifact_id: UUID) -> ArtifactRow:
    row = session.get(ArtifactRow, artifact_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.ARTIFACT_NOT_FOUND)
    return row


def _item(session: Session, item_id: UUID, *, deleted: bool = False) -> ArtifactItemRow:
    row = session.get(ArtifactItemRow, item_id)
    if row is None or (row.deleted_at is not None and not deleted):
        raise not_found(messages.ITEM_NOT_FOUND)
    return row


def _live_items(session: Session, artifact_id: UUID) -> list[ArtifactItemRow]:
    return list(
        session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.artifact_id == artifact_id,
                ArtifactItemRow.deleted_at.is_(None),
            )
        ).all()
    )


def _siblings(items: list[ArtifactItemRow], parent_id: UUID | None) -> list[ArtifactItemRow]:
    return sorted(
        (row for row in items if row.parent_item_id == parent_id),
        key=lambda row: (row.position, row.key),
    )


def _changed_item(row: ArtifactItemRow, reason: ChangeReason, by: Origin, session: Session) -> None:
    """A new version of an item, with its revision."""
    row.version += 1
    origins.write(row, "updated", by)
    row.updated_at = utcnow()
    session.flush()
    session.add(item_revision_row(row, reason, by))
    session.flush()


def _check_version(current: int, if_match: str | None, what: str) -> None:
    """`409 version_conflict` when the caller edits from another version than the stored one."""
    if if_match is None:
        return
    if if_match.strip('"') not in {str(current), f'"v{current}"'}:
        msg = messages.AT_VERSION.format(what=what, version=current)
        raise version_conflict(msg)


# - an artifact -


def patch_artifact(
    session: Session,
    artifact_id: UUID,
    *,
    fields: dict[str, Any],
    if_match: str | None,
    by: Origin,
) -> ArtifactRow:
    """Change the title, summary, content or review status of an artifact."""
    row = _live_artifact(session, artifact_id)
    _check_version(row.version, if_match, "artifact")
    problems: list[Violation] = []
    if "title" in fields and not (isinstance(fields["title"], str) and fields["title"].strip()):  # noqa: PLR2004 - older than the rule
        problems.append(Violation(RuleName.TITLE, messages.TITLE_MISSING, "title"))
    if "review_status" in fields and fields["review_status"] not in REVIEW_STATUSES:  # noqa: PLR2004 - older than the rule
        problems.append(
            Violation(RuleName.REVIEW_STATUS, messages.NOT_A_REVIEW_STATUS, "review_status")
        )
    merged = {**read_object(row.content_json), **(fields.get("content") or {})}
    if "content" in fields:  # noqa: PLR2004 - older than the rule
        problems += domain_rules.validate_content(
            str(row.kind), merged, value_lists=latest_definition().documents.value_lists()
        )
    if problems:
        raise IntegrityError(problems)
    if "title" in fields:  # noqa: PLR2004 - older than the rule
        row.title = fields["title"].strip()
    if "summary" in fields:  # noqa: PLR2004 - older than the rule
        row.summary = fields["summary"]
    if "content" in fields:  # noqa: PLR2004 - older than the rule
        row.content_json = json_bytes(merged)
    if "review_status" in fields:  # noqa: PLR2004 - older than the rule
        row.review_status = fields["review_status"]
    bump_artifact(session, row, ChangeReason.USER_EDIT, by)
    return row


def _apply_snapshot(
    row: ArtifactItemRow, snapshot: dict[str, Any], live_parents: set[UUID]
) -> None:
    """Put an item back to what a revision says: its content, place and review status."""
    row.content_json = json_bytes(snapshot.get("content", {}))
    row.position = int(snapshot.get("position", row.position))
    parent = snapshot.get("parent_item_id")
    row.parent_item_id = UUID(parent) if parent and UUID(parent) in live_parents else None
    row.review_status = ReviewStatus(snapshot.get("review_status", row.review_status))


def restore_artifact(session: Session, artifact_id: UUID, version: int, by: Origin) -> ArtifactRow:
    """Make an old version of an artifact and of its items current again, as new versions."""
    row = _live_artifact(session, artifact_id)
    revision = session.get(ArtifactRevisionRow, (artifact_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    snapshot = read_object(revision.snapshot_json)
    row.title = snapshot.get("title", row.title)
    row.summary = snapshot.get("summary")
    row.content_json = json_bytes(snapshot.get("content", {}))
    row.review_status = snapshot.get("review_status", row.review_status)
    wanted = {
        UUID(entry["item_id"]): int(entry["version"])
        for entry in read_list(revision.item_versions_json)
    }
    every = list(
        session.scalars(select(ArtifactItemRow).where(ArtifactItemRow.artifact_id == artifact_id))
    )
    parents = set(wanted)
    for item in every:
        if item.id in wanted:
            then = session.get(ItemRevisionRow, (item.id, wanted[item.id]))
            if then is None:
                continue
            item.deleted_at = None
            _apply_snapshot(item, read_object(then.snapshot_json), parents)
            _changed_item(item, ChangeReason.RESTORED, by, session)
        elif item.deleted_at is None:
            item.deleted_at = utcnow()
            _changed_item(item, ChangeReason.DELETED, by, session)
    bump_artifact(session, row, ChangeReason.RESTORED, by)
    return row


# - the items of an artifact -


def create_item(  # noqa: PLR0913 - older than the rule
    session: Session,
    artifact_id: UUID,
    *,
    kind: str,
    content: dict[str, Any],
    parent_item_id: UUID | None,
    by: Origin,
) -> ArtifactItemRow:
    """Create an item or a section by hand: the server gives it its key and puts it last under
    its parent."""
    _live_artifact(session, artifact_id)
    changes = change_set_of(session)
    parent_id = None if parent_item_id is None else str(parent_item_id)
    added = changes.add_item(str(artifact_id), ItemKind(kind), content, parent_id)
    save_changes(session, changes, EditJournal(by))
    return _item(session, UUID(added.id))


def reorder_items(
    session: Session,
    artifact_id: UUID,
    *,
    parent_item_id: UUID | None,
    ids: list[UUID],
    by: Origin,
) -> None:
    """Change the order of the items under one parent: `ids` lists each of them once."""
    artifact = _live_artifact(session, artifact_id)
    siblings = _siblings(_live_items(session, artifact_id), parent_item_id)
    if sorted(ids) != sorted(row.id for row in siblings):
        raise _refuse(RuleName.REORDER, messages.REORDER_INCOMPLETE, "ids")
    by_id = {row.id: row for row in siblings}
    changed = False
    for position, item_id in enumerate(ids, start=1):
        row = by_id[item_id]
        if row.position != position:
            row.position = position
            _changed_item(row, ChangeReason.USER_EDIT, by, session)
            changed = True
    if changed:
        bump_artifact(session, artifact, ChangeReason.USER_EDIT, by)


def move_item(
    session: Session,
    item_id: UUID,
    *,
    parent_item_id: UUID | None,
    position: int,
    by: Origin,
) -> ArtifactItemRow:
    """Move an item, with everything inside it, under another parent of the same artifact."""
    _live_artifact(session, _item(session, item_id).artifact_id)
    changes = change_set_of(session)
    parent_id = None if parent_item_id is None else str(parent_item_id)
    changes.move_item(str(item_id), parent_id, position, reason=ChangeReason.USER_EDIT)
    save_changes(session, changes, EditJournal(by))
    return _item(session, item_id)


def delete_item(session: Session, item_id: UUID, by: Origin) -> None:
    """Soft delete: the item gets a new version with the reason `deleted` and leaves the lists.
    A section that still holds items is refused."""
    row = _item(session, item_id)
    artifact = _live_artifact(session, row.artifact_id)
    if any(entry.parent_item_id == item_id for entry in _live_items(session, row.artifact_id)):
        raise invalid_state(messages.ITEM_HOLDS_ITEMS)
    row.deleted_at = utcnow()
    _changed_item(row, ChangeReason.DELETED, by, session)
    bump_artifact(session, artifact, ChangeReason.USER_EDIT, by)


def restore_item(session: Session, item_id: UUID, version: int, by: Origin) -> ArtifactItemRow:
    """Make an old version of an item current again, as a new version; it also brings back an
    item that was deleted."""
    row = _item(session, item_id, deleted=True)
    artifact = _live_artifact(session, row.artifact_id)
    revision = session.get(ItemRevisionRow, (item_id, version))
    if revision is None:
        raise not_found(messages.VERSION_NOT_FOUND)
    parents = {entry.id for entry in _live_items(session, row.artifact_id)}
    row.deleted_at = None
    _apply_snapshot(row, read_object(revision.snapshot_json), parents)
    _changed_item(row, ChangeReason.RESTORED, by, session)
    bump_artifact(session, artifact, ChangeReason.RESTORED, by)
    return row
