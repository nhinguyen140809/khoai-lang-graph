"""The assistant over the database session of its caller: the reads of the project, the thread and
the tools behind the context that the reply of the application asks of them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.application.ports import ReplyContext
from khoailanggraph.modules.assistant.application.reply import ReplyRequest
from khoailanggraph.modules.assistant.application.reply import decide as decide_reply
from khoailanggraph.modules.assistant.infrastructure import commands, tools
from khoailanggraph.modules.runs.adapters import project_run_reads, run_role_models
from khoailanggraph.modules.threads.adapters import async_thread_message_store
from khoailanggraph.modules.workflow import MAIN_WORKFLOW
from khoailanggraph.shared.system_clock import monotonic_now

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.application.answers import (
        AssistantDecision,
        ToolCall,
        UiCommand,
    )
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.assistant.application.reply_outcome import AssistantOutcome
    from khoailanggraph.modules.assistant.application.watcher import Watcher
    from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs.adapters import RunSettings
    from khoailanggraph.modules.threads import ThreadSnapshot
    from khoailanggraph.modules.usage.adapters import UsageSettings
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.model_id import ModelId


@dataclass(frozen=True)
class Asked:
    """A message to decide about, with what it is decided with."""

    project: ProjectSnapshot
    thread: ThreadSnapshot
    content: str
    user_id: UserId
    settings: RunSettings
    usage: UsageSettings
    limits: AssistantSettings
    clients: ModelClients
    # The configuration of the run that the message would start.
    run_config: RunConfig


class SqlReplyContext(ReplyContext):
    """The context of a reply, read through the session of the caller."""

    def __init__(self, session: AsyncSession, asked: Asked) -> None:
        self._session = session
        self._asked = asked
        budget = asked.usage.default_monthly_budget_usd
        self._tools = tools.ToolContext(
            session, asked.project, asked.user_id, budget, asked.run_config, asked.limits
        )

    @property
    def reads(self) -> ReadLog:
        """What the reads have looked at until now."""
        return self._tools.reads

    def role_models(self) -> Mapping[AgentRole, ModelId]:  # noqa: PLR6301 - a method of the port
        """The role map of a run, read at call time."""
        return run_role_models()

    async def project_head(self) -> str:
        """The head of the project: what it is called and where its work stands. What it holds, and
        the rest, the assistant reads with its tools."""
        project = self._asked.project
        reads = project_run_reads(self._session)
        latest = await reads.latest_run(project.id, MAIN_WORKFLOW.name)
        return "\n".join(
            [
                f"- name: {project.name or 'not named yet'}",
                f"- language of the documents: {project.output_language}",
                "- the latest run: none yet"
                if latest is None
                else f"- the latest run: {latest.status} at {latest.current_stage}",
            ]
        )

    async def history(self) -> str:
        """The last messages of the thread, the oldest first."""
        settings = self._asked.settings
        latest = await async_thread_message_store(self._session).reads.latest_messages(
            self._asked.thread.id, settings.history_max_messages
        )
        limit = settings.history_max_message_chars
        return "\n".join(message.history_line(limit) for message in reversed(latest)) or "(none)"

    def tool_catalog(self) -> str:
        """The reads that the model may ask for, one line each."""
        return tools.catalog_of(tools.READ_TOOLS, self._asked.limits)

    async def run_tool(self, call: ToolCall) -> str:
        """What one read gives the model."""
        return await tools.run_tool(call.tool, self._tools, call.key)

    def subject_of(self, call: ToolCall) -> str | None:
        """The title of the record that the read looked at, or the words of the user for a read
        that looks for them."""
        tool = tools.known_tools().get(call.tool)
        if self.reads.subject:
            return self.reads.subject
        return call.key if tool is not None and tool.key_is_words else None

    async def kept_commands(self, decision: AssistantDecision) -> list[UiCommand]:
        """The commands of the answer that the client may run in this project."""
        return await commands.kept_commands(self._session, self._asked.project, decision)


async def decide(
    session: AsyncSession, asked: Asked, watcher: Watcher | None = None
) -> AssistantOutcome:
    """Which kind the message is, and for a question about the application, its answer, read
    through `session`."""
    request = ReplyRequest(asked.project, asked.content, asked.clients, monotonic_now)
    return await decide_reply(request, SqlReplyContext(session, asked), watcher)
