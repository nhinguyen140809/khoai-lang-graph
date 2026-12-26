"""Which of the commands that an answer names may leave: the ones whose need this project meets."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from khoailanggraph.modules.workflow import CommandNeed, command_catalog
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from khoailanggraph.modules.assistant.application.answers import AssistantDecision, UiCommand
    from khoailanggraph.modules.assistant.application.ports import CommandTargets
    from khoailanggraph.shared.types.aggregate_ids import ProjectId

logger = structlog.get_logger(__name__)


async def kept_commands(
    decision: AssistantDecision, project_id: ProjectId, targets: CommandTargets
) -> list[UiCommand]:
    """The commands the client may run: a key of the catalog whose need this project meets.

    What each need checks is one entry of `_CHECKS`, keyed by the `needs` of the catalog, so a
    command that needs something already checked is a line of the catalog and nothing here.
    """
    catalog = command_catalog()
    kept: list[UiCommand] = []
    for command in decision.commands:
        entry = catalog.get(command.command)
        check = _CHECKS.get(entry["needs"]) if entry is not None else None
        if check is not None and await check(targets, project_id, command):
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


async def _needs_nothing(  # noqa: RUF029 - every check of a command is awaited
    targets: CommandTargets,  # noqa: ARG001 - the shape of every check
    project_id: ProjectId,  # noqa: ARG001 - the shape of every check
    command: UiCommand,  # noqa: ARG001 - the shape of every check
) -> bool:
    return True


async def _needs_document(
    targets: CommandTargets, project_id: ProjectId, command: UiCommand
) -> bool:
    """Whether the command names a live document of this project: the only ids it may open."""
    wanted = _as_uuid(command.artifact_id)
    return wanted is not None and await targets.has_artifact(project_id, ArtifactId(wanted))


async def _needs_item(targets: CommandTargets, project_id: ProjectId, command: UiCommand) -> bool:
    """Whether the command names a live item of this project: the only ids it may open."""
    wanted = _as_uuid(command.item_id)
    return wanted is not None and await targets.has_item(project_id, ItemId(wanted))


async def _needs_review(
    targets: CommandTargets,
    project_id: ProjectId,
    command: UiCommand,  # noqa: ARG001 - the shape of every check
) -> bool:
    """Whether a run of the project waits for the user: what `open_review` brings into view."""
    return await targets.has_review_waiting(project_id)


# What each `needs` of the catalog checks before a command leaves. A `needs` that is not here keeps
# its commands from leaving, and a test fails on a catalog that names one.
_CHECKS: dict[
    CommandNeed,
    Callable[[CommandTargets, ProjectId, UiCommand], Awaitable[bool]],
] = {
    CommandNeed.NONE: _needs_nothing,
    CommandNeed.ARTIFACT: _needs_document,
    CommandNeed.ITEM: _needs_item,
    CommandNeed.REVIEW: _needs_review,
}
