"""The trace links read and written through the synchronous session of a change of the artifacts,
so that a link is saved in the same transaction as the items it joins."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select, update

from khoailanggraph.modules.artifacts import TraceLinkStore
from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow
from khoailanggraph.shared.ids.random_ids import UUID, new_id
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy import ColumnElement
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import ItemId, ProjectId, RunId
    from khoailanggraph.shared.kernel.workflow_kinds import LinkType


class SqlTraceLinkStore(TraceLinkStore):
    """The trace links of the projects, through the session of the caller, who commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def links_from(self, item_id: ItemId) -> list[LinkEntry]:
        """The current links whose source is the item."""
        return self._links(TraceLinkRow.source_item_id == item_id)

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> list[LinkEntry]:
        """The current links of one type in a project."""
        return self._links(
            TraceLinkRow.project_id == project_id, TraceLinkRow.link_type == link_type
        )

    def add_link(
        self,
        link: LinkEntry,
        *,
        project_id: ProjectId,
        target_version: int,
        run_id: RunId | None,
        step_id: UUID | None,
    ) -> None:
        """Keep the link as the current one between its two items, made while the target had
        `target_version`; a current link of the same type between them is removed."""
        same = (
            TraceLinkRow.source_item_id == link.source_id,
            TraceLinkRow.target_item_id == link.target_id,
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
                project_id=project_id,
                link_type=link.link_type,
                source_item_id=link.source_id,
                target_item_id=link.target_id,
                target_version=target_version,
                source_quote=link.source_quote,
                target_quote=link.target_quote,
                note=link.note,
                created_by_run_id=run_id,
                created_by_step_id=step_id,
            )
        )
        self._session.flush()

    def follow_version(self, item_id: ItemId, version: int) -> None:
        """The item got `version` without a change of its words: a link that was up to date with
        the version before is up to date with this one."""
        self._session.execute(
            update(TraceLinkRow)
            .where(
                TraceLinkRow.target_item_id == item_id,
                TraceLinkRow.target_version == version - 1,
                TraceLinkRow.deleted_at.is_(None),
            )
            .values(target_version=version)
            .execution_options(synchronize_session=False)
        )

    def remove_links_of_steps(self, project_id: ProjectId, step_ids: Collection[UUID]) -> None:
        """Remove the current links of a project that the steps made."""
        now = utcnow()
        for link in self._session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.project_id == project_id,
                TraceLinkRow.deleted_at.is_(None),
                TraceLinkRow.created_by_step_id.in_(step_ids),
            )
        ).all():
            link.deleted_at = now
        self._session.flush()

    def _links(self, *where: ColumnElement[bool]) -> list[LinkEntry]:
        rows = self._session.scalars(
            select(TraceLinkRow)
            .where(*where, TraceLinkRow.deleted_at.is_(None))
            .order_by(TraceLinkRow.id)
        )
        return [
            LinkEntry(
                link_type=row.link_type,
                source_id=row.source_item_id,
                target_id=row.target_item_id,
                source_quote=row.source_quote,
                target_quote=row.target_quote,
                note=row.note,
            )
            for row in rows
        ]


def trace_link_store(session: Session) -> TraceLinkStore:
    """The trace links read and written through the synchronous session of the caller."""
    return SqlTraceLinkStore(session)


def remove_links_of_steps(
    session: Session, project_id: ProjectId, step_ids: Collection[UUID]
) -> None:
    """Remove the current links of a project that the steps made, through the session of the
    caller, who commits."""
    SqlTraceLinkStore(session).remove_links_of_steps(project_id, step_ids)
