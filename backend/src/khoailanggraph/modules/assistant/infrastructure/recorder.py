"""The run of the assistance workflow that a message replied to has.

The assistant replies as a job of the server. Its run starts `running` with one step of the agent
`assistant`, and ends `succeeded` with a note of kind `tool` for each read it made, the usage and
the cost of the reply, the events that a stream of the run would have sent, and the reply as a
message of the run. A client reads it as it reads any run: the agent, its acts, the uses of its
tools and its reply.

The reply is stored as a message of the thread, so it survives a reload and reads like every other
line of the conversation. What the calls cost is kept in the ledger of the usage, as costs of the
step; they stay counted when the message enters the workflow instead and the run is removed.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.assistant.application.ports import ReplyRecorder
from khoailanggraph.modules.assistant.infrastructure import reply_run_rows
from khoailanggraph.modules.assistant.infrastructure.tables import HandedOnMessageRow
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs import NewRun, Run
from khoailanggraph.modules.runs.adapters import run_store
from khoailanggraph.modules.threads import (
    ArtifactLink,
    ItemLink,
    MessageAuthor,
    MessageCommand,
    NewMessage,
)
from khoailanggraph.modules.threads.adapters import async_thread_message_store
from khoailanggraph.modules.workflow import ASSISTANCE, fit_note
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId, RunId
from khoailanggraph.shared.types.language import Language

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.application.answers import AssistantDecision
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.assistant.application.reply_outcome import AssistantOutcome
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.types.aggregate_ids import UserId


def _note_of(name: str, subject: str | None) -> dict[str, str] | None:
    """The note of kind `tool` for a call, in the words of its tool and what it was about; none for
    a tool that the definition does not declare or does not show."""
    tool = ASSISTANCE.tool_named(name)
    # A tool that the definition does not show to the user leaves no note and sends no event.
    if tool is None or not tool.visible:
        return None
    text = fit_note(f"{tool.title}: {subject}" if subject else tool.title)
    return {"kind": "tool", "tool": name, "text": text, "created_at": utcnow().isoformat()}


def _run_config(language: str) -> dict[str, object]:
    return {
        "models": {},
        "review_checkpoints": [],
        "output_language": language,
        "max_steps": ASSISTANCE.max_reads + 1,
        "max_cost_usd": None,
        "parameters": {"max_reads": ASSISTANCE.max_reads},
    }


class SqlReplyRecorder(ReplyRecorder):
    """The run of a reply, kept through the session of the caller, in its transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_handed_on(
        self,
        user_id: UserId,
        project: ProjectSnapshot,
        thread: ThreadSnapshot,
        outcome: AssistantOutcome,
    ) -> None:
        """Keep the message that the assistant handed on, as a row of its own."""
        row = HandedOnMessageRow(
            user_id=user_id,
            project_id=project.id,
            thread_id=thread.id,
            kind=outcome.decision.kind,
            model_id=outcome.model_id,
        )
        self._session.add(row)
        await self._session.flush()

    async def start(self, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage) -> Run:
        """Write the run of the assistance workflow that replies to a message, while it works.

        The run is `running` with its one step; `message` is the message of the user, which becomes
        a message of the run. `UnfinishedRunExistsError` says that the thread has an unfinished run
        of the assistance workflow already: the message waits for it.
        """
        project = await projects_facade(self._session).project_of_any_owner(thread.project_id)
        language = Language.EN if project is None else project.output_language
        new_run = NewRun(
            id=RunId(new_id()),
            thread_id=thread.id,
            project_id=thread.project_id,
            started_by=user_id,
            workflow_name=ASSISTANCE.name,
            workflow_version=ASSISTANCE.version,
            current_stage=ASSISTANCE.agent_stage,
            config=MappingProxyType(_run_config(language)),
            retry_of_run_id=None,
            retry_from_step_id=None,
            chosen_settings=MappingProxyType({}),
        )
        run = await self._session.run_sync(reply_run_rows.start_run, new_run, utcnow())
        await async_thread_message_store(self._session).deliveries.attach_to_run(
            [message.id], run.id
        )
        return run

    async def begin_again(self, run: Run, reason: str) -> None:
        """Reply in a new step: the process that replied stopped in the last one. What that step
        cost stays in the run, and the messages that it took in wait for the new one."""
        lost_step_id = await self._session.run_sync(
            reply_run_rows.begin_step_again, run.id, reason, utcnow()
        )
        if lost_step_id is not None:
            await async_thread_message_store(self._session).deliveries.take_back_from_step(
                lost_step_id
            )

    async def record_cost(self, run: Run, model_id: str, usage: UsageTotals) -> None:
        """Keep the model of the step, and in the ledger of the usage what its calls cost since the
        last time: `usage` is what the step has cost until now. Both are written in the transaction
        of the caller."""
        await self._session.run_sync(reply_run_rows.record_step_cost, run.id, model_id, usage)

    async def note_call(self, run: Run, tool: str, subject: str | None) -> None:
        """Show a call of a tool in the run as it starts: a note of kind `tool` on its step, and the
        event that a stream of the run sends for it."""
        note = _note_of(tool, subject)
        if note is not None:
            await self._session.run_sync(reply_run_rows.add_note, run.id, note)

    async def take_arrived(self, run: Run, first: ThreadMessage) -> list[ThreadMessage]:
        """The messages that came into the run while it works, taken in by its step now: they were
        `pending`, and are `delivered` in the step. `first` is the message that the run replies
        to."""
        step_id = await self._session.run_sync(reply_run_rows.working_step_id, run.id)
        store = async_thread_message_store(self._session)
        arrived = [
            message
            for message in await store.reads.pending_messages(run.thread_id)
            if message.run_id == run.id and message.id != first.id
        ]
        await store.deliveries.mark_delivered([message.id for message in arrived], step_id)
        return arrived

    async def finish(
        self, thread: ThreadSnapshot, run: Run, outcome: AssistantOutcome
    ) -> ThreadMessage:
        """End the run of a reply: its usage and cost, and the reply as a message of the run, with
        the commands that the client runs once. The notes of its calls were written as they were
        made."""
        await async_thread_message_store(self._session).writes.lock_thread(thread.id)
        await self.record_cost(run, outcome.model_id, outcome.usage)
        await self._session.run_sync(
            reply_run_rows.finish_run, run.id, len(outcome.reads.calls) + 1, utcnow()
        )
        return await self._post_reply(thread, outcome.decision, outcome.reads, run_id=run.id)

    async def discard(self, run: Run) -> None:
        """Remove the run made for a message that turned out to belong to the work of the project:
        it has no reply to show."""
        await async_thread_message_store(self._session).writes.lock_thread(run.thread_id)
        await self._session.run_sync(lambda sync: run_store(sync).discard(run.id))

    async def fail(self, run: Run, reason: str) -> None:
        """End the run of a reply that could not be written."""
        await async_thread_message_store(self._session).writes.lock_thread(run.thread_id)
        await self._session.run_sync(reply_run_rows.fail_run, run.id, reason, utcnow())

    async def _post_reply(
        self,
        thread: ThreadSnapshot,
        decision: AssistantDecision,
        reads: ReadLog,
        run_id: RunId | None = None,
    ) -> ThreadMessage:
        """The answer as a message of the thread, so it reads with the other lines after a reload.

        It names the documents and items that were read to answer, as the messages of the agents
        name what they were written from.
        """
        return await async_thread_message_store(self._session).writes.post(
            thread.id,
            NewMessage(
                author=MessageAuthor.AGENT,
                content=decision.text,
                run_id=run_id,
                agent_role=ASSISTANCE.agent_role,
                artifact_links=tuple(
                    ArtifactLink(
                        artifact_id=ArtifactId(UUID(read["artifact_id"])),
                        kind=read["kind"],
                        title=read["title"],
                        version=read["version"],
                    )
                    for read in reads.artifacts.values()
                ),
                item_links=tuple(
                    ItemLink(
                        item_id=ItemId(UUID(read["item_id"])),
                        kind=read["kind"],
                        key=read["key"],
                        version=read["version"],
                    )
                    for read in reads.items.values()
                ),
                commands=tuple(
                    MessageCommand(
                        command=command.command,
                        artifact_id=command.artifact_id,
                        item_id=command.item_id,
                        label=command.label,
                    )
                    for command in decision.commands
                ),
            ),
        )


def reply_recorder(session: AsyncSession) -> ReplyRecorder:
    """The recorder of the runs of replies, over the session of the caller."""
    return SqlReplyRecorder(session)
