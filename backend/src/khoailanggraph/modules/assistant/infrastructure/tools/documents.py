"""The reads about the documents of the project."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.modules.artifacts.infrastructure.service import list_artifact_items
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactRow
from khoailanggraph.modules.documents import documents_facade
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.types.aggregate_ids import ArtifactId
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind

from .text import fields_of, fit, title_of, whole_lines

if TYPE_CHECKING:
    from .registry import ToolContext


async def latest_artifact(ctx: ToolContext, kind: ArtifactKind) -> ArtifactRow | None:
    """The newest document of `kind`: the one a person means when they name the document."""
    return await ctx.session.scalar(
        select(ArtifactRow)
        .where(
            ArtifactRow.project_id == ctx.project.id,
            ArtifactRow.kind == kind,
            ArtifactRow.deleted_at.is_(None),
        )
        .order_by(ArtifactRow.created_at.desc(), ArtifactRow.version.desc())
        .limit(1)
    )


async def _artifact_by_id(ctx: ToolContext, artifact_id: ArtifactId) -> ArtifactRow | None:
    """A document by its id, only when it is one of this project."""
    return await ctx.session.scalar(
        select(ArtifactRow).where(
            ArtifactRow.id == artifact_id,
            ArtifactRow.project_id == ctx.project.id,
            ArtifactRow.deleted_at.is_(None),
        )
    )


def _name_and_start(key: str) -> tuple[str, int]:
    """The document that a key names and the first item to list, such as `research_corpus 41`."""
    name, _, start = key.strip().rpartition(" ")
    if name and start.isdecimal():
        return name.strip(), max(int(start), 1)
    return key.strip(), 1


def _as_id(name: str) -> UUID | None:
    try:
        return UUID(name)
    except ValueError:
        return None


async def read_document(ctx: ToolContext, key: str | None) -> str:
    """One document of the project: its own fields, then its items, a part at a time."""
    if key is None or not key.strip():
        kinds = sorted({row.kind for row in await artifacts_of(ctx)})
        return "Name the kind of the document. This project has: " + ", ".join(kinds) + "."
    name, start = _name_and_start(key)
    artifact_id = _as_id(name)
    if artifact_id is None:
        artifact = await latest_artifact(ctx, ArtifactKind(name))
    else:
        artifact = await _artifact_by_id(ctx, ArtifactId(artifact_id))
    if artifact is None:
        return f"This project has no {name} document yet."
    ctx.reads.note_artifact(artifact)
    ctx.reads.subject = artifact.title
    head = (
        f"{artifact.title} ({artifact.kind}), id {artifact.id}, version {artifact.version}, "
        f"{artifact.review_status}"
    )
    # The fields of the document come with its first items; a later part lists only items.
    content = read_object(artifact.content_json) if start == 1 else {}
    fields = fields_of(content, ctx.limits.assistant_item_max_field_chars)
    own = fit(head, fields, ctx.limits.assistant_document_max_content_chars)
    return "\n".join([own, await _outline(ctx, artifact, name, start)])


async def _outline(ctx: ToolContext, artifact: ArtifactRow, name: str, start: int) -> str:
    """The items of a document from `start` on, and the key that reads the ones after them."""
    items, following = await list_artifact_items(
        ctx.session,
        artifact.id,
        kind=None,
        review_status=None,
        parent_item_id=None,
        limit=ctx.limits.assistant_read_max_rows,
        cursor=start - 1,
    )
    if not items:
        return "no items" if start == 1 else f"no items from number {start} on"
    title_chars = ctx.limits.assistant_read_max_title_chars
    lines = [
        f"{item.outline_number} {item.key}: {title_of(item.content, title_chars)}" for item in items
    ]
    shown = whole_lines(lines, ctx.limits.assistant_document_max_outline_chars)
    end = start + len(shown) - 1
    text = "\n".join([f"items {start} to {end}:", *shown])
    if following is None and len(shown) == len(lines):
        return text
    return f"{text}\n(more items: read `{name} {end + 1}`)"


async def artifacts_of(ctx: ToolContext) -> list[ArtifactRow]:
    """The documents that the agents wrote for the project, oldest first."""
    rows = await ctx.session.scalars(
        select(ArtifactRow)
        .where(ArtifactRow.project_id == ctx.project.id, ArtifactRow.deleted_at.is_(None))
        .order_by(ArtifactRow.created_at, ArtifactRow.id)
        .limit(ctx.limits.assistant_read_max_scanned_documents)
    )
    return list(rows)


async def list_documents(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """The documents that the agents wrote, each with the id that a command may open it by, and
    the files that the user uploaded."""
    documents = (await artifacts_of(ctx))[: ctx.limits.assistant_read_max_rows]
    for document in documents:
        ctx.reads.note_artifact(document)
    written = [
        f"- id {row.id} | {row.kind} | {row.title} | version {row.version} | {row.review_status}"
        for row in documents
    ]
    files = await documents_facade(ctx.session).page_of_project(
        ctx.project.id, cursor=0, limit=ctx.limits.assistant_read_max_rows
    )
    uploaded = [
        f"- {file.title} | {file.filename} | {file.format} | version {file.latest_version}"
        for file in files.summaries
    ]
    if files.next_cursor is not None:
        uploaded.append("(more files are not listed)")
    return "\n".join(
        [
            *(["documents:", *written] if written else ["This project has no document yet."]),
            *(["files the user uploaded:", *uploaded] if uploaded else ["no uploaded file"]),
        ]
    )
