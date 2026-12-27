"""Reads the saved entries of a project, and gives the numbers of the item keys, for a change
set."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, EntryLookup, ItemEntry
from khoailanggraph.modules.artifacts.domain.kinds.keys import KeyNumbers
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
    ProjectKeyCounterRow,
)
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.application.ports import TraceLinkStore
    from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import LinkType


class SqlEntryLookup(EntryLookup):
    """The saved entries, read through the session of the caller; the trace links through the
    store of the links on the same session."""

    def __init__(self, session: Session, link_store: TraceLinkStore) -> None:
        self._session = session
        self._link_store = link_store

    def artifact(self, artifact_id: ArtifactId) -> ArtifactEntry | None:
        """An artifact by its id."""
        row = self._session.get(ArtifactRow, artifact_id)
        return None if row is None or row.deleted_at is not None else artifact_entry(row)

    def newest_artifact(
        self, project_id: ProjectId, kind: ArtifactKind, subject_id: ItemId | None = None
    ) -> ArtifactEntry | None:
        """The artifact of a kind that was created last, about `subject_id` when it is given."""
        statement = select(ArtifactRow).where(
            ArtifactRow.project_id == project_id,
            ArtifactRow.kind == kind,
            ArtifactRow.deleted_at.is_(None),
        )
        if subject_id is not None:
            statement = statement.where(ArtifactRow.subject_item_id == subject_id)
        newest_first = (ArtifactRow.created_at.desc(), ArtifactRow.id.desc())
        row = self._session.scalars(statement.order_by(*newest_first).limit(1)).first()
        return None if row is None else artifact_entry(row)

    def artifacts_of_kind(self, project_id: ProjectId, kind: ArtifactKind) -> list[ArtifactEntry]:
        """The artifacts of a kind in a project, the oldest first."""
        rows = self._session.scalars(
            select(ArtifactRow)
            .where(
                ArtifactRow.project_id == project_id,
                ArtifactRow.kind == kind,
                ArtifactRow.deleted_at.is_(None),
            )
            .order_by(ArtifactRow.created_at, ArtifactRow.id)
        )
        return [artifact_entry(row) for row in rows]

    def item(self, item_id: ItemId) -> ItemEntry | None:
        """An item by its id."""
        row = self._session.get(ArtifactItemRow, item_id)
        return None if row is None or row.deleted_at is not None else item_entry(row)

    def items_of(self, artifact_id: ArtifactId) -> list[ItemEntry]:
        """The items of an artifact, in the order of their positions."""
        rows = self._session.scalars(
            select(ArtifactItemRow)
            .where(
                ArtifactItemRow.artifact_id == artifact_id,
                ArtifactItemRow.deleted_at.is_(None),
            )
            .order_by(ArtifactItemRow.position, ArtifactItemRow.key)
        )
        return [item_entry(row) for row in rows]

    def item_count(self, artifact_id: ArtifactId) -> int:
        """How many items the artifact ever had, the deleted ones included."""
        count = select(func.count()).where(ArtifactItemRow.artifact_id == artifact_id)
        return int(self._session.scalar(count) or 0)

    def links_from(self, item_id: ItemId) -> list[LinkEntry]:
        """The links whose source is the item."""
        return self._link_store.links_from(item_id)

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> list[LinkEntry]:
        """All links of a type in a project."""
        return self._link_store.links_of_type(project_id, link_type)


class SqlKeyNumbers(KeyNumbers):
    """The key counters of the projects. A number is taken in the transaction of the caller, apart
    from the item that uses it: when the item is never saved, the number is left out."""

    def __init__(self, session: Session) -> None:
        self._session = session
        # For each counter that gave numbers here: the last number before the first one given,
        # and the last one given.
        self._given: dict[tuple[ProjectId, str], tuple[int, int]] = {}

    def next_number(self, project_id: ProjectId, counter: str) -> int:
        """The next number of a counter of a project."""
        row = self._session.get(ProjectKeyCounterRow, (project_id, counter))
        if row is None:
            row = ProjectKeyCounterRow(project_id=project_id, prefix=counter, last_number=0)
            self._session.add(row)
        before = int(row.last_number)
        row.last_number += 1
        self._session.flush()
        first_before = self._given.get((project_id, counter), (before, before))[0]
        self._given[project_id, counter] = (first_before, int(row.last_number))
        return int(row.last_number)

    def give_back(self) -> None:
        """See the port. The counters stay locked by the transaction that changed them, so no
        other one gave a number meanwhile."""
        for (project_id, counter), (first_before, last) in self._given.items():
            row = self._session.get(ProjectKeyCounterRow, (project_id, counter))
            if row is not None and row.last_number == last:
                row.last_number = first_before
        self._given.clear()
        self._session.flush()


def artifact_entry(row: ArtifactRow) -> ArtifactEntry:
    """An artifact row as an entry of the workflow."""
    return ArtifactEntry(
        id=row.id,
        project_id=row.project_id,
        kind=ArtifactKind(row.kind),
        title=row.title,
        content=read_object(row.content_json),
        summary=row.summary,
        subject_id=row.subject_item_id,
        version=row.version,
        review_status=ReviewStatus(row.review_status),
    )


def item_entry(row: ArtifactItemRow) -> ItemEntry:
    """An item row as an entry of the workflow."""
    return ItemEntry(
        id=row.id,
        project_id=row.project_id,
        artifact_id=row.artifact_id,
        kind=ItemKind(row.kind),
        key=row.key,
        content=read_object(row.content_json),
        parent_id=row.parent_item_id,
        position=row.position,
        version=row.version,
        review_status=ReviewStatus(row.review_status),
    )
