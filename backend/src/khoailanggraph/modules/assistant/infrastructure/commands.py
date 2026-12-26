"""The commands that an answer may ask the client to run: how the model reads them, and which of the
ones it names may leave."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import select

from khoailanggraph.modules.artifacts import project_artifact_reads
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.workflow.shared import catalogs
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId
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
    kept: list[UiCommand] = []
    for command in decision.commands:
        entry = catalog.get(command.command)
        check = _CHECKS.get(entry["needs"]) if entry is not None else None
        if check is not None and await check(session, project, command):
            kept.append(command)
        else:
            logger.warning(
                "assistant command dropped: not in the catalog, or it names nothing of the project",
                command=command.command,
                artifact_id=command.artifact_id,
                item_id=command.item_id,
            )
    return kept


def _as_uuid(text: str | None) -> UUID | None:
    """The id that a command names, or None when it names none or a text that is not an id."""
    if text is None:
        return None
    try:
        return UUID(text)
    except ValueError:
        return None


async def _document_in_project(
    session: AsyncSession, project: ProjectSnapshot, artifact_id: str | None
) -> bool:
    """Whether the live document is one of this project: the only ids a command may open."""
    wanted = _as_uuid(artifact_id)
    if wanted is None:
        return False
    artifact_reads = project_artifact_reads(session)
    return await artifact_reads.artifact_in_project(project.id, ArtifactId(wanted)) is not None


async def _item_in_project(
    session: AsyncSession, project: ProjectSnapshot, item_id: str | None
) -> bool:
    """Whether the live item is one of this project: the only ids a command may open."""
    wanted = _as_uuid(item_id)
    if wanted is None:
        return False
    return (
        await project_artifact_reads(session).item_in_project(project.id, ItemId(wanted))
        is not None
    )


async def _has_review_waiting(session: AsyncSession, project: ProjectSnapshot) -> bool:
    """Whether a run of the project waits for the user: what `open_review` brings into view."""
    found = await session.scalar(
        select(RunRow.id)
        .where(RunRow.project_id == project.id, RunRow.status == RunStatus.INTERRUPTED)
        .limit(1)
    )
    return found is not None


async def _needs_nothing(  # noqa: RUF029 - every check of a command is awaited
    session: AsyncSession,  # noqa: ARG001 - the shape of every check
    project: ProjectSnapshot,  # noqa: ARG001 - the shape of every check
    command: UiCommand,  # noqa: ARG001 - the shape of every check
) -> bool:
    return True


async def _needs_document(
    session: AsyncSession, project: ProjectSnapshot, command: UiCommand
) -> bool:
    return await _document_in_project(session, project, command.artifact_id)


async def _needs_item(session: AsyncSession, project: ProjectSnapshot, command: UiCommand) -> bool:
    return await _item_in_project(session, project, command.item_id)


async def _needs_review(
    session: AsyncSession,
    project: ProjectSnapshot,
    command: UiCommand,  # noqa: ARG001 - the shape of every check
) -> bool:
    return await _has_review_waiting(session, project)


# What each `needs` of the catalog checks before a command leaves. A `needs` that is not here keeps
# its commands from leaving, and a test fails on a catalog that names one.
_CHECKS: dict[
    catalogs.CommandNeed,
    Callable[[AsyncSession, ProjectSnapshot, UiCommand], Awaitable[bool]],
] = {
    catalogs.CommandNeed.NONE: _needs_nothing,
    catalogs.CommandNeed.ARTIFACT: _needs_document,
    catalogs.CommandNeed.ITEM: _needs_item,
    catalogs.CommandNeed.REVIEW: _needs_review,
}
