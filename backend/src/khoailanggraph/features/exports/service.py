"""Export use cases: request a file, generate it, list, read and download it."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 - older than the rule
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from khoailanggraph.domain.statuses import ExportStatus, ReviewStatus
from khoailanggraph.features.exports import messages, renderers, schemas
from khoailanggraph.features.exports.models import ExportRow
from khoailanggraph.modules import trace_links
from khoailanggraph.modules.artifacts.infrastructure import service as artifact_service
from khoailanggraph.modules.projects import ProjectSnapshot, projects_facade
from khoailanggraph.modules.workflow.requirements_engineering import (
    latest_definition,
    latest_link_types,
)
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.json_bytes import json_bytes, read_list
from khoailanggraph.platform.paging import fetch_page
from khoailanggraph.shared.types.errors import field_invalid, invalid_state, not_found

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.platform.file_store import FileStore


def export_view(row: ExportRow, file_url: Callable[[UUID], str]) -> schemas.Export:
    """An export as the client reads it; a ready one carries the address of its file, which
    `file_url` gives for the id of the export."""
    return schemas.Export(
        id=str(row.id),
        project_id=str(row.project_id),
        template=row.template,
        format=row.format,
        status=row.status,
        file_name=row.file_name,
        size_bytes=row.size_bytes,
        download_url=file_url(row.id) if row.status == ExportStatus.READY else None,
        requested_by=str(row.requested_by),
        included_artifacts=[
            schemas.ArtifactRef.model_validate(ref)
            for ref in read_list(row.included_artifacts_json)
        ],
        created_at=row.created_at,
    )


def check_request(body: schemas.ExportBody) -> dict[str, Any]:
    """The template of the definition that the request names, when the format is one it lists
    and one that can be generated; otherwise `422 validation_failed` at the field."""
    templates = latest_definition().documents.export_templates()
    template = templates.get(body.template)
    if template is None:
        raise field_invalid(field="template", message=messages.NOT_A_TEMPLATE)
    if body.format not in template["formats"]:
        msg = messages.TEMPLATE_FORMATS.format(formats=", ".join(template["formats"]))
        raise field_invalid(field="format", message=msg)
    if body.format not in renderers.SUPPORTED_FORMATS:
        raise field_invalid(field="format", message=messages.FORMAT_NOT_AVAILABLE)
    return dict(template)


def _numbered(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The items numbered over themselves, `1`, `2` … and `1.1` … as the outline of the file runs.

    The number is what a reader counts, not the identity of the item (its key is): a row left out
    of the document leaves no gap, so the fourth requirement of a file reads as 4. The depth comes
    back with it, because the heading level of an item is read off it.
    """
    present = {item["id"] for item in items}
    children: dict[str | None, list[dict[str, Any]]] = {}
    for item in items:
        parent = item["parent_item_id"] if item["parent_item_id"] in present else None
        children.setdefault(parent, []).append(item)

    def walk(parent: str | None, prefix: str, depth: int) -> None:
        for index, item in enumerate(children.get(parent, []), start=1):
            number = f"{prefix}{index}"
            item["outline_number"] = number
            item["depth"] = depth
            walk(str(item["id"]), f"{number}.", depth + 1)

    walk(None, "", 1)
    return items


async def _gather(
    session: AsyncSession, project: ProjectSnapshot, template: dict[str, Any]
) -> renderers.ExportData:
    """The documents of the project that a template takes, at their current versions."""
    kinds = set(template["artifact_kinds"])
    artifacts, _next = await artifact_service.list_project_artifacts(
        session, project.id, limit=10_000, cursor=0
    )
    documents = []
    for artifact in artifacts:
        if artifact.kind not in kinds:
            continue
        items, _next = await artifact_service.list_artifact_items(
            session,
            UUID(artifact.id),
            kind=None,
            review_status=None,
            parent_item_id=None,
            limit=10_000,
            cursor=0,
        )
        # A superseded item is history: the newer one that replaced it says what the document
        # stands for, and printing both reads as the same thing twice.
        kept = [
            item.model_dump(mode="json")
            for item in items
            if item.review_status != ReviewStatus.SUPERSEDED
        ]
        documents.append(
            renderers.Document(
                artifact=artifact.model_dump(mode="json"),
                items=_numbered(kept),
            )
        )
    matrix = None
    if template["key"] == "traceability_matrix":  # noqa: PLR2004 - older than the rule
        reads = trace_links.build_traceability(session, latest_link_types)
        matrix = trace_links.matrix_view(await reads.matrix(project.id)).model_dump()
    return renderers.ExportData(
        project_name=project.name or "Untitled project",
        template_title=str(template["title"]),
        documents=documents,
        matrix=matrix,
    )


async def create_export(
    session: AsyncSession,
    *,
    store: FileStore,
    project: ProjectSnapshot,
    user_id: UUID,
    body: schemas.ExportBody,
) -> ExportRow:
    """Generate the file of a template in a format from the documents of the project, and keep
    the exact versions it holds."""
    template = check_request(body)
    # A format that the check let through is one that the renderers support.
    export_format = renderers.ExportFormat(body.format)
    data = await _gather(session, project, template)
    if not data.documents:
        raise invalid_state(messages.NO_DOCUMENT_FOR_TEMPLATE)
    content = renderers.render(body.template, export_format, data)
    storage_key = await store.save(content)
    row = ExportRow(
        id=new_id(),
        project_id=project.id,
        requested_by=user_id,
        template=body.template,
        format=export_format,
        status=ExportStatus.READY,
        included_artifacts_json=json_bytes(
            [
                {
                    "artifact_id": str(document.artifact["id"]),
                    "kind": document.artifact["kind"],
                    "title": document.artifact["title"],
                    "version": document.artifact["version"],
                }
                for document in data.documents
            ]
        ),
        file_name=f"{body.template}.{renderers.EXTENSIONS[export_format]}",
        size_bytes=len(content),
        storage_key=storage_key,
    )
    session.add(row)
    await session.flush()
    return row


async def list_exports(
    session: AsyncSession,
    project_id: UUID,
    *,
    cursor: int,
    limit: int,
    file_url: Callable[[UUID], str],
) -> tuple[list[schemas.Export], int | None]:
    """The exports of a project, newest first."""
    statement = (
        select(ExportRow)
        .where(ExportRow.project_id == project_id)
        .order_by(ExportRow.created_at.desc(), ExportRow.id)
    )
    rows, next_cursor = await fetch_page(session, statement, cursor=cursor, limit=limit)
    return [export_view(row, file_url) for row in rows], next_cursor


async def get_export_row(session: AsyncSession, export_id: UUID, owner_id: UUID) -> ExportRow:
    """The export row of this owner; an export of another user answers like a missing one."""
    row = await session.get(ExportRow, export_id)
    if row is None or not await projects_facade(session).is_open_to(row.project_id, owner_id):
        raise not_found(messages.EXPORT_NOT_FOUND)
    return row


def file_path(store: FileStore, row: ExportRow) -> Path:
    """Where the file of a ready export is; 404 when it is not ready or is gone."""
    path = None if row.storage_key is None else store.path_of(row.storage_key)
    if row.status != ExportStatus.READY or path is None:
        raise not_found(messages.EXPORT_FILE_GONE)
    return path


__all__ = ["utcnow"]
