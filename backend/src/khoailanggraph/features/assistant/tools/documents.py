"""The reads about the documents of the project."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.features.artifacts.models import ArtifactRow
from khoailanggraph.features.artifacts.service import list_artifact_items
from khoailanggraph.shared.text import truncate

from .text import ANSWER_LIMIT, LIST_LIMIT, title_of

if TYPE_CHECKING:
    from .registry import ToolContext

# How many documents of a project are looked at.
DOCUMENT_LIMIT = 100


async def latest_artifact(ctx: ToolContext, kind: str) -> ArtifactRow | None:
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


async def read_document(ctx: ToolContext, kind: str | None) -> str:
    """One document of the project: its head and the list of its items."""
    if kind is None or not kind.strip():
        kinds = sorted({row.kind for row in await artifacts_of(ctx)})
        return "Name the kind of the document. This project has: " + ", ".join(kinds) + "."
    artifact = await latest_artifact(ctx, kind.strip())
    if artifact is None:
        return f"This project has no {kind.strip()} document yet."
    items, _next = await list_artifact_items(
        ctx.session,
        UUID(str(artifact.id)),
        kind=None,
        review_status=None,
        parent_item_id=None,
        limit=LIST_LIMIT,
        cursor=0,
    )
    ctx.reads.note_artifact(artifact)
    ctx.reads.subject = artifact.title
    head = (
        f"{artifact.title} ({artifact.kind}), version {artifact.version}, "
        f"{artifact.review_status}, {len(items)} items listed"
    )
    lines = [f"{item.outline_number} {item.key}: {title_of(item.content)}" for item in items]
    return truncate("\n".join([head, *lines]), ANSWER_LIMIT)


async def artifacts_of(ctx: ToolContext) -> list[ArtifactRow]:
    """The documents that the agents wrote for the project, oldest first."""
    rows = await ctx.session.scalars(
        select(ArtifactRow)
        .where(ArtifactRow.project_id == ctx.project.id, ArtifactRow.deleted_at.is_(None))
        .order_by(ArtifactRow.created_at, ArtifactRow.id)
        .limit(DOCUMENT_LIMIT)
    )
    return list(rows)


async def list_documents(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """The documents of the project, each with the id that a command may open it by."""
    documents = await artifacts_of(ctx)
    if not documents:
        return "This project has no document yet."
    for document in documents[:LIST_LIMIT]:
        ctx.reads.note_artifact(document)
    return truncate(
        "\n".join(
            f"- id {row.id} | {row.kind} | {row.title} | version {row.version} | "
            f"{row.review_status}"
            for row in documents[:LIST_LIMIT]
        ),
        ANSWER_LIMIT,
    )
