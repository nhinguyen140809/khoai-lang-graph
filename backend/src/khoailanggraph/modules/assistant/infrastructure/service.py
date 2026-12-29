"""The assistant over the database session of its caller: the reads of the project, the thread and
the tools behind the context that the reply of the application asks of them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.application.ports import (
    CommandTargets,
    ReadToolSpec,
    ReplyContext,
    ThreadHistory,
)
from khoailanggraph.modules.assistant.application.reply import ReplyRequest
from khoailanggraph.modules.assistant.application.reply import decide as decide_reply
from khoailanggraph.modules.assistant.domain.decisions import ToolName
from khoailanggraph.modules.assistant.infrastructure import tools
from khoailanggraph.modules.assistant.infrastructure.commands import SqlCommandTargets
from khoailanggraph.modules.runs import MemoryScope
from khoailanggraph.modules.runs.adapters import (
    memory_summary_store,
    project_run_reads,
    run_role_models,
)
from khoailanggraph.modules.threads import MessageId
from khoailanggraph.modules.threads.adapters import async_thread_message_store
from khoailanggraph.modules.workflow import MAIN_WORKFLOW
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.time.system_clock import monotonic_now

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.application.answers import (
        ToolCall,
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
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class Asked:
    """A message to decide about, with what it is decided with."""

    project: ProjectSnapshot
    thread: ThreadSnapshot
    content: str
    # The place of the message in its thread: the history is what came before it.
    message_sequence: int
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

    async def history(self) -> ThreadHistory:
        """The latest summary of the thread, and the messages after it that came before the one
        that the assistant answers."""
        thread_id = self._asked.thread.id
        scope = MemoryScope(kind=MemoryScopeKind.THREAD, scope_id=thread_id)
        summary = await self._session.run_sync(
            lambda session: memory_summary_store(session).latest(scope)
        )
        after = None if summary is None else MessageId(summary.last_source_id)
        messages = await async_thread_message_store(self._session).reads.messages_after(
            thread_id, after
        )
        lines = [
            message.history_line()
            for message in messages
            if message.sequence < self._asked.message_sequence
        ]
        return ThreadHistory("" if summary is None else summary.content, "\n".join(lines))

    def read_tools(self) -> list[ReadToolSpec]:
        """The reads that the model may make, with the settings that their descriptions name."""
        values = self._asked.limits.model_dump()
        return [
            ReadToolSpec(ToolName(tool.name), tool.description.format(**values), tool.arguments)
            for tool in tools.READ_TOOLS
        ]

    async def run_tool(self, call: ToolCall) -> str:
        """What one read gives the model."""
        return await tools.run_tool(call.tool, self._tools, call.arguments)

    def subject_of(self, call: ToolCall) -> str | None:
        """The title of the record that the read looked at, or the words of the user for a read
        that looks for them."""
        if self.reads.subject:
            return self.reads.subject
        tool = tools.known_tools().get(call.tool)
        words = () if tool is None else tool.subjects(call.arguments)
        return ", ".join(words) if words else None

    @property
    def command_targets(self) -> CommandTargets:
        """See the port."""
        return SqlCommandTargets(self._session)


async def decide(
    session: AsyncSession, asked: Asked, watcher: Watcher | None = None
) -> AssistantOutcome:
    """Which kind the message is, and for a question about the application, its answer, read
    through `session`."""
    request = ReplyRequest(asked.project, asked.content, asked.clients, monotonic_now)
    return await decide_reply(request, SqlReplyContext(session, asked), watcher)
