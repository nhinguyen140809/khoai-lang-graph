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
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from pydantic import BaseModel, JsonValue
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.types.user_id import UserId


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
    """One read the model may ask for. A name in braces in the description stands for the setting
    of that name. Build one with `assistant_read_tool`, which checks the arguments of each call."""

    name: str
    description: str
    # The model of the arguments, each field with the words that say what to put in it.
    arguments: type[BaseModel]
    # Checks the arguments that the model sent, then reads.
    run: Callable[[ToolContext, Mapping[str, JsonValue]], Awaitable[str]]
    # What a call was about, in the words of the user, such as a text to look for, for the note of
    # the read. A read of one record is noted by the title of the record instead.
    subjects: Callable[[Mapping[str, JsonValue]], Sequence[str]]


def no_subjects(_arguments: BaseModel) -> Sequence[str]:
    """What a call of a read of records is about in the words of the user: nothing."""
    return ()


def assistant_read_tool[ArgsT: BaseModel](
    name: str,
    description: str,
    arguments: type[ArgsT],
    run: Callable[[ToolContext, ArgsT], Awaitable[str]],
    subjects: Callable[[ArgsT], Sequence[str]] = no_subjects,
) -> Tool:
    """One tool whose read takes its arguments as `arguments`. The type of the arguments stays in
    here, so that tools with arguments of different types fit in one tuple."""

    async def run_checked(ctx: ToolContext, sent: Mapping[str, JsonValue]) -> str:
        return await run(ctx, arguments.model_validate(sent))

    def subjects_of(sent: Mapping[str, JsonValue]) -> Sequence[str]:
        return subjects(arguments.model_validate(sent))

    return Tool(name, description, arguments, run_checked, subjects_of)
