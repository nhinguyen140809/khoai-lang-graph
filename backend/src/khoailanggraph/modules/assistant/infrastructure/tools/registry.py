"""What a tool of the assistant is: one entry per tool, so a new one is a line, not a branch.

A tool reads one thing of the project and returns a short text for the model. It never writes, never
calls a model, and never receives a project id from the model: the context holds the project and the
user the server already resolved, so a tool cannot reach another project's data.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.application.read_log import ReadLog

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.types.aggregate_ids import UserId


@dataclass(frozen=True)
class ToolContext:
    """What every tool reads with: the open session, the project, who asked, the budget of a user
    with none of their own, the configuration that a run started now would have, how much one read
    may give, and what was read."""

    session: AsyncSession
    project: ProjectSnapshot
    user_id: UserId
    default_budget_usd: float | None
    run_config: RunConfig
    limits: AssistantSettings

    @cached_property
    def reads(self) -> ReadLog:
        """What the tools have read until now."""
        return ReadLog(self.limits.assistant_max_references)


@dataclass(frozen=True)
class Tool:
    """One read the model may ask for. `arg` says what the model puts in `key`; a
    name in braces in the description stands for the setting of that name."""

    name: str
    description: str
    arg: str
    run: Callable[[ToolContext, str | None], Awaitable[str]]
    # Whether `key` is words of the user to show in the note, such as a text to look for; any other
    # key names a record, which the note shows by its title.
    key_is_words: bool = False


def catalog_of(tools: Sequence[Tool], limits: AssistantSettings) -> str:
    """The list of tools as the model reads it: one line each, with what it may put in `key`."""
    values = limits.model_dump()
    return "\n".join(
        f"- `{tool.name}` ({tool.arg}): {tool.description.format(**values)}" for tool in tools
    )
