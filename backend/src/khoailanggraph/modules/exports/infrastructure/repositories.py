"""The repository of the exports over their table, in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from pydantic import TypeAdapter
from sqlalchemy import select

from khoailanggraph.modules.exports.domain.export import Export, ExportPage, IncludedArtifact
from khoailanggraph.modules.exports.domain.export_template import ExportTemplateKey
from khoailanggraph.modules.exports.domain.repositories import (
    ExportReadRepository,
    ExportWriteRepository,
)
from khoailanggraph.modules.exports.infrastructure.tables import ExportRow
from khoailanggraph.shared.database.json_bytes import json_bytes, read_list
from khoailanggraph.shared.database.paging import fetch_page
from khoailanggraph.shared.kernel.aggregate_ids import parse_artifact_id
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind  # noqa: TC001 - pydantic reads the annotations of a TypedDict at run time
from khoailanggraph.shared.time.utc import assume_utc

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class _IncludedRecord(TypedDict):
    """An artifact that an export holds, as its row keeps it."""

    artifact_id: str
    kind: ArtifactKind
    title: str
    version: int


_INCLUDED = TypeAdapter(list[_IncludedRecord])


def _export_of(row: ExportRow) -> Export:
    return Export(
        id=row.id,
        project_id=row.project_id,
        requested_by=row.requested_by,
        template=ExportTemplateKey(row.template),
        format=row.format,
        status=row.status,
        file_name=row.file_name,
        size_bytes=row.size_bytes,
        storage_key=row.storage_key,
        included_artifacts=tuple(
            IncludedArtifact(
                artifact_id=parse_artifact_id(entry["artifact_id"]),
                kind=entry["kind"],
                title=entry["title"],
                version=entry["version"],
            )
            for entry in _INCLUDED.validate_python(read_list(row.included_artifacts_json))
        ),
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
    )


def _row_of(export: Export) -> ExportRow:
    return ExportRow(
        id=export.id,
        project_id=export.project_id,
        requested_by=export.requested_by,
        template=export.template,
        format=export.format,
        status=export.status,
        included_artifacts_json=json_bytes(
            [
                {
                    "artifact_id": str(included.artifact_id),
                    "kind": included.kind,
                    "title": included.title,
                    "version": included.version,
                }
                for included in export.included_artifacts
            ]
        ),
        file_name=export.file_name,
        size_bytes=export.size_bytes,
        storage_key=export.storage_key,
        created_at=export.created_at,
        updated_at=export.updated_at,
    )


class SqlExportRepository(ExportReadRepository, ExportWriteRepository):
    """The exports in their table, through the session of the caller."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def by_id(self, export_id: UUID) -> Export | None:
        """The export with this id; None when there is none."""
        row = await self._session.get(ExportRow, export_id)
        return None if row is None else _export_of(row)

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> ExportPage:
        """The exports of a project, newest first."""
        statement = (
            select(ExportRow)
            .where(ExportRow.project_id == project_id)
            .order_by(ExportRow.created_at.desc(), ExportRow.id)
        )
        rows, next_cursor = await fetch_page(self._session, statement, cursor=cursor, limit=limit)
        return ExportPage([_export_of(row) for row in rows], next_cursor)

    async def add(self, export: Export) -> None:
        """Keep a new export, written when the session flushes."""
        self._session.add(_row_of(export))
        await self._session.flush()
