"""The commands that an answer may ask the client to run: how the model reads them, and which of the
ones it names may leave."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import select

from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.workflow.shared import catalogs
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.infrastructure.schemas import AssistantDecision, UiCommand
    from khoailanggraph.modules.projects import ProjectSnapshot

logger = structlog.get_logger(__name__)


def command_lines() -> str:
    """The commands the client can run, one line each, as the model reads them."""
    return "\n".join(
        f"- `{key}` (needs {entry['needs']}): {entry['description']}"
        for key, entry in catalogs.command_catalog().items()
    )


async def kept_commands(
    session: AsyncSession, project: ProjectSnapshot, decision: AssistantDecision
) -> list[UiCommand]:
    """The commands the client may run: a key of the catalog whose need this project meets.

    What each need checks is one entry of `_CHECKS`, keyed by the `needs` of the catalog, so a
    command that needs something already checked is a line of the catalog and nothing here.
    """
    catalog = catalogs.command_catalog()
    known = await _document_ids(session, project)
    kept: list[UiCommand] = []
    for command in decision.commands:
        entry = catalog.get(command.command)
        check = _CHECKS.get(entry["needs"]) if entry is not None else None
        if check is not None and await check(session, project, command, known):
            kept.append(command)
        else:
            logger.warning(
                "assistant command dropped: not in the catalog, or it names nothing of the project",
                command=command.command,
                artifact_id=command.artifact_id,
                item_id=command.item_id,
            )
    return kept


async def _document_ids(session: AsyncSession, project: ProjectSnapshot) -> set[str]:
    """The ids of the live documents of the project, the only ones that a command may name."""
    rows = await session.scalars(
        select(ArtifactRow.id).where(
            ArtifactRow.project_id == project.id, ArtifactRow.deleted_at.is_(None)
        )
    )
    return {str(row) for row in rows}


async def _item_in_project(
    session: AsyncSession, project: ProjectSnapshot, item_id: str | None
) -> bool:
    """Whether the item exists in this project: the only ids a command may open."""
    if item_id is None:
        return False
    try:
        wanted = UUID(item_id)
    except ValueError:
        return False
    found = await session.scalar(
        select(ArtifactItemRow.id).where(
            ArtifactItemRow.id == wanted,
            ArtifactItemRow.project_id == project.id,
            ArtifactItemRow.deleted_at.is_(None),
        )
    )
    return found is not None


async def _has_review_waiting(session: AsyncSession, project: ProjectSnapshot) -> bool:
    """Whether a run of the project waits for the user: what `open_review` brings into view."""
    found = await session.scalar(
        select(RunRow.id)
        .where(RunRow.project_id == project.id, RunRow.status == RunStatus.INTERRUPTED)
        .limit(1)
    )
    return found is not None


async def _needs_nothing(  # noqa: RUF029 - every check of a command is awaited
    session: AsyncSession,  # noqa: ARG001 - older than the rule
    project: ProjectSnapshot,  # noqa: ARG001 - older than the rule
    command: UiCommand,  # noqa: ARG001 - older than the rule
    known: set[str],  # noqa: ARG001 - older than the rule
) -> bool:
    return True


async def _needs_document(  # noqa: RUF029 - every check of a command is awaited
    session: AsyncSession,  # noqa: ARG001 - older than the rule
    project: ProjectSnapshot,  # noqa: ARG001 - older than the rule
    command: UiCommand,
    known: set[str],
) -> bool:
    return command.artifact_id is not None and command.artifact_id in known


async def _needs_item(
    session: AsyncSession,
    project: ProjectSnapshot,
    command: UiCommand,
    known: set[str],  # noqa: ARG001 - older than the rule
) -> bool:
    return await _item_in_project(session, project, command.item_id)


async def _needs_review(
    session: AsyncSession,
    project: ProjectSnapshot,
    command: UiCommand,  # noqa: ARG001 - older than the rule
    known: set[str],  # noqa: ARG001 - older than the rule
) -> bool:
    return await _has_review_waiting(session, project)


# What each `needs` of the catalog checks before a command leaves. A `needs` that is not here keeps
# its commands from leaving, and a test fails on a catalog that names one.
_CHECKS: dict[
    catalogs.CommandNeed,
    Callable[[AsyncSession, ProjectSnapshot, UiCommand, set[str]], Awaitable[bool]],
] = {
    catalogs.CommandNeed.NONE: _needs_nothing,
    catalogs.CommandNeed.ARTIFACT: _needs_document,
    catalogs.CommandNeed.ITEM: _needs_item,
    catalogs.CommandNeed.REVIEW: _needs_review,
}
