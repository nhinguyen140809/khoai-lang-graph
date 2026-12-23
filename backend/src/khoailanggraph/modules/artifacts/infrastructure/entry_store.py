"""Reads the saved entries of a project, and gives the numbers of the item keys, for a change
set."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.domain.entries import (
    ArtifactEntry,
    ArtifactKind,
    EntryLookup,
    ItemEntry,
    ItemKind,
    LinkEntry,
    LinkType,
)
from khoailanggraph.domain.keys import KeyNumbers
from khoailanggraph.domain.statuses import ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ArtifactRow,
    ProjectKeyCounterRow,
    TraceLinkRow,
)
from khoailanggraph.platform.ids import UUID
from khoailanggraph.platform.json_bytes import read_object

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement
    from sqlalchemy.orm import Session


class SqlEntryLookup(EntryLookup):
    """The saved entries, read through the session of the caller."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def artifact(self, artifact_id: str) -> ArtifactEntry | None:
        """An artifact by its id."""
        row = self._session.get(ArtifactRow, UUID(artifact_id))
        return None if row is None or row.deleted_at is not None else _artifact_entry(row)

    def newest_artifact(
        self, project_id: str, kind: ArtifactKind, subject_id: str | None = None
    ) -> ArtifactEntry | None:
        """The artifact of a kind that was created last, about `subject_id` when it is given."""
        statement = select(ArtifactRow).where(
            ArtifactRow.project_id == UUID(project_id),
            ArtifactRow.kind == kind,
            ArtifactRow.deleted_at.is_(None),
        )
        if subject_id is not None:
            statement = statement.where(ArtifactRow.subject_item_id == UUID(subject_id))
        newest_first = (ArtifactRow.created_at.desc(), ArtifactRow.id.desc())
        row = self._session.scalars(statement.order_by(*newest_first).limit(1)).first()
        return None if row is None else _artifact_entry(row)

    def item(self, item_id: str) -> ItemEntry | None:
        """An item by its id."""
        row = self._session.get(ArtifactItemRow, UUID(item_id))
        return None if row is None or row.deleted_at is not None else _item_entry(row)

    def items_of(self, artifact_id: str) -> list[ItemEntry]:
        """The items of an artifact, in the order of their positions."""
        rows = self._session.scalars(
            select(ArtifactItemRow)
            .where(
                ArtifactItemRow.artifact_id == UUID(artifact_id),
                ArtifactItemRow.deleted_at.is_(None),
            )
            .order_by(ArtifactItemRow.position, ArtifactItemRow.key)
        )
        return [_item_entry(row) for row in rows]

    def item_count(self, artifact_id: str) -> int:
        """How many items the artifact ever had, the deleted ones included."""
        count = select(func.count()).where(ArtifactItemRow.artifact_id == UUID(artifact_id))
        return int(self._session.scalar(count) or 0)

    def links_from(self, item_id: str) -> list[LinkEntry]:
        """The links whose source is the item."""
        return self._links(TraceLinkRow.source_item_id == UUID(item_id))

    def links_of_type(self, project_id: str, link_type: LinkType) -> list[LinkEntry]:
        """All links of a type in a project."""
        return self._links(
            TraceLinkRow.project_id == UUID(project_id), TraceLinkRow.link_type == link_type
        )

    def _links(self, *where: ColumnElement[bool]) -> list[LinkEntry]:
        rows = self._session.scalars(
            select(TraceLinkRow)
            .where(*where, TraceLinkRow.deleted_at.is_(None))
            .order_by(TraceLinkRow.id)
        )
        return [
            LinkEntry(
                link_type=LinkType(row.link_type),
                source_id=str(row.source_item_id),
                target_id=str(row.target_item_id),
                source_quote=row.source_quote,
                target_quote=row.target_quote,
                note=row.note,
            )
            for row in rows
        ]


class SqlKeyNumbers(KeyNumbers):
    """The key counters of the projects. A number is taken in the transaction of the caller, apart
    from the item that uses it: when the item is never saved, the number is left out."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def next_number(self, project_id: str, counter: str) -> int:
        """The next number of a counter of a project."""
        row = self._session.get(ProjectKeyCounterRow, (UUID(project_id), counter))
        if row is None:
            row = ProjectKeyCounterRow(project_id=UUID(project_id), prefix=counter, last_number=0)
            self._session.add(row)
        row.last_number += 1
        self._session.flush()
        return int(row.last_number)


def _artifact_entry(row: ArtifactRow) -> ArtifactEntry:
    return ArtifactEntry(
        id=str(row.id),
        project_id=str(row.project_id),
        kind=ArtifactKind(row.kind),
        title=row.title,
        content=read_object(row.content_json),
        summary=row.summary,
        subject_id=None if row.subject_item_id is None else str(row.subject_item_id),
        version=row.version,
        review_status=ReviewStatus(row.review_status),
    )


def _item_entry(row: ArtifactItemRow) -> ItemEntry:
    return ItemEntry(
        id=str(row.id),
        project_id=str(row.project_id),
        artifact_id=str(row.artifact_id),
        kind=ItemKind(row.kind),
        key=row.key,
        content=read_object(row.content_json),
        parent_id=None if row.parent_item_id is None else str(row.parent_item_id),
        position=row.position,
        version=row.version,
        review_status=ReviewStatus(row.review_status),
    )
