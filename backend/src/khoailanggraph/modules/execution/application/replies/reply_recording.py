"""The run of the assistance workflow that replies to a message: it starts `running` with the one
step of the assistant, shows the calls of its tools as they are made, and ends with the reply as a
message of the run, or is removed when the message belongs to the workflow."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.execution.application.replies import reply_run_state
from khoailanggraph.modules.runs import NewRun, RunChoices
from khoailanggraph.modules.threads import (
    ArtifactLink,
    ItemLink,
    MessageAuthor,
    MessageCommand,
    NewMessage,
)
from khoailanggraph.modules.workflow import ASSISTANCE, fit_note
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, RunId
from khoailanggraph.shared.texts.language import Language

if TYPE_CHECKING:
    from khoailanggraph.modules.assistant import AssistantOutcome, HandedOnLog
    from khoailanggraph.modules.execution.application.replies.reply_run_state import RunStateUnit
    from khoailanggraph.modules.projects import ProjectsFacade, ProjectSnapshot
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.threads import (
        AsyncThreadMessageStore,
        ThreadMessage,
        ThreadSnapshot,
    )
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.time.clock import Clock
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ReplyRunStores:
    """What the run of a reply is kept in, all in the transaction of the reply."""

    # The project of the thread, for the language of the run.
    projects: ProjectsFacade
    messages: AsyncThreadMessageStore
    run_state: RunStateUnit
    handed_on: HandedOnLog


class ReplyRunRecording:
    """The run of a reply, kept in the stores of the transaction of the reply."""

    def __init__(
        self,
        stores: ReplyRunStores,
        *,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._stores = stores
        self._clock = clock
        self._new_id = new_id

    async def start(self, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage) -> Run:
        """Write the run of the assistance workflow that replies to a message, while it works.

        The run is `running` with its one step; `message` is the message of the user, which becomes
        a message of the run. `UnfinishedRunExistsError` says that the thread has an unfinished run
        of the assistance workflow already: the message waits for it.
        """
        project = await self._stores.projects.project_of_any_owner(thread.project_id)
        language = Language.EN if project is None else project.output_language
        new_run = NewRun(
            id=RunId(self._new_id()),
            thread_id=thread.id,
            project_id=thread.project_id,
            started_by=user_id,
            workflow_name=ASSISTANCE.name,
            workflow_version=ASSISTANCE.version,
            current_stage=ASSISTANCE.agent_stage,
            config=MappingProxyType(_run_config(language)),
            retry_of_run_id=None,
            retry_from_step_id=None,
            choices=RunChoices(),
        )
        run = await self._stores.run_state.write(
            lambda stores: reply_run_state.start_run(stores, new_run)
        )
        await self._stores.messages.deliveries.attach_to_run([message.id], run.id)
        return run

    async def begin_again(self, run: Run, reason: str) -> None:
        """Reply in a new step: the process that replied stopped in the last one. What that step
        cost stays in the run, and the messages that it took in wait for the new one."""
        lost_step_id = await self._stores.run_state.write(
            lambda stores: reply_run_state.begin_step_again(stores, run.id, reason)
        )
        if lost_step_id is not None:
            await self._stores.messages.deliveries.take_back_from_step(lost_step_id)

    async def record_cost(self, run: Run, model_id: str, usage: UsageTotals) -> None:
        """Keep the model of the step, and in the ledger of the usage what its calls cost since the
        last time: `usage` is what the step has cost until now."""
        await self._stores.run_state.write(
            lambda stores: reply_run_state.record_step_cost(stores, run.id, model_id, usage)
        )

    async def note_call(self, run: Run, tool: str, subject: str | None) -> None:
        """Show a call of a tool in the run as it starts: a note of kind `tool` on its step, and the
        event that a stream of the run sends for it."""
        note = self._note_of(tool, subject)
        if note is not None:
            await self._stores.run_state.write(
                lambda stores: reply_run_state.add_note(stores, run.id, note)
            )

    async def take_arrived(self, run: Run, first: ThreadMessage) -> list[ThreadMessage]:
        """The messages that came into the run while it works, taken in by its step now: they were
        `pending`, and are `delivered` in the step. `first` is the message that the run replies
        to."""
        step_id = await self._stores.run_state.write(
            lambda stores: reply_run_state.working_step_id(stores, run.id)
        )
        messages = self._stores.messages
        arrived = [
            message
            for message in await messages.reads.pending_messages(run.thread_id)
            if message.run_id == run.id and message.id != first.id
        ]
        await messages.deliveries.mark_delivered([message.id for message in arrived], step_id)
        return arrived

    async def finish(
        self, thread: ThreadSnapshot, run: Run, outcome: AssistantOutcome
    ) -> ThreadMessage:
        """End the run of a reply: its usage and cost, and the reply as a message of the run, with
        the commands that the client runs once. The notes of its calls were written as they were
        made."""
        await self._stores.messages.writes.lock_thread(thread.id)
        await self.record_cost(run, outcome.model_id, outcome.usage)
        calls = len(outcome.reads.calls) + 1
        await self._stores.run_state.write(
            lambda stores: reply_run_state.finish_run(stores, run.id, calls)
        )
        return await self._post_reply(thread, outcome, run.id)

    async def discard(self, run: Run) -> None:
        """Remove the run made for a message that turned out to belong to the work of the project:
        it has no reply to show."""
        await self._stores.messages.writes.lock_thread(run.thread_id)
        await self._stores.run_state.write(
            lambda stores: reply_run_state.discard_run(stores, run.id)
        )

    async def fail(self, run: Run, reason: str) -> None:
        """End the run of a reply that could not be written."""
        await self._stores.messages.writes.lock_thread(run.thread_id)
        await self._stores.run_state.write(
            lambda stores: reply_run_state.fail_run(stores, run.id, reason)
        )

    async def record_handed_on(
        self,
        user_id: UserId,
        project: ProjectSnapshot,
        thread: ThreadSnapshot,
        outcome: AssistantOutcome,
    ) -> None:
        """Keep that the assistant handed the message on to the workflow."""
        await self._stores.handed_on.record(
            user_id, project.id, thread.id, outcome.decision.kind, outcome.model_id
        )

    def _note_of(self, name: str, subject: str | None) -> dict[str, str] | None:
        """The note of kind `tool` for a call, in the words of its tool and what it was about; none
        for a tool that the definition does not declare or does not show."""
        tool = ASSISTANCE.tool_named(name)
        # A tool that the definition does not show to the user leaves no note and sends no event.
        if tool is None or not tool.visible:
            return None
        text = fit_note(f"{tool.title}: {subject}" if subject else tool.title)
        return {"kind": "tool", "tool": name, "text": text, "created_at": self._clock().isoformat()}

    async def _post_reply(
        self, thread: ThreadSnapshot, outcome: AssistantOutcome, run_id: RunId
    ) -> ThreadMessage:
        """The answer as a message of the thread, so it reads with the other lines after a reload.

        It names the documents and items that were read to answer, as the messages of the agents
        name what they were written from.
        """
        decision, reads = outcome.decision, outcome.reads
        return await self._stores.messages.writes.post(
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


def _run_config(language: str) -> dict[str, object]:
    """The configuration of a run of the assistance workflow."""
    return {
        "models": {},
        "review_checkpoints": [],
        "output_language": language,
        "max_steps": ASSISTANCE.answer_loop.max_reads + 1,
        "max_cost_usd": None,
        "parameters": {"max_reads": ASSISTANCE.answer_loop.max_reads},
    }
