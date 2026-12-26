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

from khoailanggraph.modules.assistant.infrastructure.tables import HandedOnMessageRow
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs import NewRun, Run, RunStep
from khoailanggraph.modules.runs.adapters import run_event_log, run_step_store, run_store
from khoailanggraph.modules.threads import (
    ArtifactLink,
    ItemLink,
    MessageAuthor,
    MessageCommand,
    NewMessage,
)
from khoailanggraph.modules.threads.adapters import async_thread_message_store
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.modules.workflow import ASSISTANCE, StepStatus, fit_note
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId, RunId
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.assistant.infrastructure.schemas import AssistantDecision
    from khoailanggraph.modules.assistant.infrastructure.service import AssistantOutcome
    from khoailanggraph.modules.assistant.infrastructure.tools import ReadLog
    from khoailanggraph.modules.model_access import Usage
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot
    from khoailanggraph.shared.types.aggregate_ids import UserId

# The only node of the workflow: the definition names it and its stage, and the step is theirs.
NODE = ASSISTANCE.agent_node


async def record_handed_on(
    session: AsyncSession,
    user_id: UserId,
    project: ProjectSnapshot,
    thread: ThreadSnapshot,
    outcome: AssistantOutcome,
) -> None:
    """Keep the message that the assistant handed on to the workflow, with its kind and model."""
    row = HandedOnMessageRow(
        user_id=user_id,
        project_id=project.id,
        thread_id=thread.id,
        kind=outcome.decision.kind,
        model_id=outcome.model_id,
    )
    session.add(row)
    await session.flush()


async def record_reply(
    session: AsyncSession,
    thread: ThreadSnapshot,
    decision: AssistantDecision,
    reads: ReadLog,
    run_id: RunId | None = None,
) -> ThreadMessage:
    """The answer as a message of the thread, so it reads with the other lines after a reload.

    It names the documents and items that were read to answer, as the messages of the agents name
    what they were written from.
    """
    return await async_thread_message_store(session).writes.post(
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


async def start_reply(
    session: AsyncSession, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage
) -> Run:
    """Write the run of the assistance workflow that replies to a message, while it works.

    The run is `running` with its one step; `message` is the message of the user, which becomes a
    message of the run. `UnfinishedRunExistsError` says that the thread has an unfinished run of
    the assistance workflow already: the message waits for it.
    """
    project = await projects_facade(session).project_of_any_owner(thread.project_id)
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
    run = await session.run_sync(_start, new_run, utcnow())
    await async_thread_message_store(session).deliveries.attach_to_run([message.id], run.id)
    return run


class _Recording:
    """The run of a reply and the step that the assistant works in, read and changed in one
    synchronous transaction."""

    def __init__(self, sync: Session) -> None:
        self._sync = sync
        self.runs = run_store(sync)
        self.steps = run_step_store(sync)
        self._events = run_event_log(sync)
        self.step: RunStep | None = None

    def read(self, run_id: RunId) -> Run | None:
        """The run as it is stored now, and its last step, which the assistant works in."""
        run = self.runs.current(run_id)
        if run is not None:
            self.step = self.steps.last_step_after(run_id, 0)
        return run

    def tell(
        self, run: Run, kind: RunEventType, data: Mapping[str, object], step_id: UUID | None = None
    ) -> None:
        """Add the next event of the run, about one of its steps or about the run itself."""
        run.note_last_event(self._events.append(run.id, kind, data, step_id), utcnow())

    def begin_step(self, run: Run, now: datetime) -> None:
        """Add the next step of the run, which is the assistant at work."""
        stage = ASSISTANCE.agent_stage
        step = RunStep.begin(
            step_id=new_id(),
            run_id=run.id,
            sequence=run.begin_step(stage),
            node=NODE,
            agent_role=ASSISTANCE.agent_role,
            stage=stage,
            iteration=0,
            subject_item_id=None,
            now=now,
        )
        self.steps.add(step)
        self.step = step
        data = {"node": NODE, "step_id": str(step.id), "agent_role": NODE, "stage": stage}
        self.tell(run, RunEventType.NODE_START, data, step.id)

    def keep(self, run: Run) -> None:
        """Write what changed of the run and of its working step."""
        self.runs.save(run)
        if self.step is not None:
            self.steps.save(self.step)
        self._sync.flush()


def _start(sync: Session, new_run: NewRun, now: datetime) -> Run:
    recording = _Recording(sync)
    run = recording.runs.start(new_run)
    run.begin_walk(now)
    recording.begin_step(run, now)
    recording.keep(run)
    return run


async def begin_again(session: AsyncSession, run: Run, reason: str) -> None:
    """Reply in a new step: the process that replied stopped in the last one. What that step cost
    stays in the run, and the messages that it took in wait for the new one."""
    lost_step_id = await session.run_sync(_begin_again, run.id, reason, utcnow())
    if lost_step_id is not None:
        await async_thread_message_store(session).deliveries.take_back_from_step(lost_step_id)


def _begin_again(sync: Session, run_id: RunId, reason: str, now: datetime) -> UUID | None:
    recording = _Recording(sync)
    run = recording.read(run_id)
    if run is None:
        return None
    lost = recording.step
    if lost is not None:
        lost.undo(now, reason)
        recording.steps.save(lost)
        data = {"node": NODE, "step_id": str(lost.id), "status": lost.status}
        recording.tell(run, RunEventType.NODE_END, data, lost.id)
    recording.begin_step(run, now)
    recording.keep(run)
    return None if lost is None else lost.id


async def record_cost(session: AsyncSession, run: Run, model_id: str, usage: Usage) -> None:
    """Keep the model of the step, and in the ledger of the usage what its calls cost since the
    last time: `usage` is what the step has cost until now. Both are written in the transaction of
    the caller."""
    await session.run_sync(_record_cost, run.id, model_id, usage)


def _record_cost(sync: Session, run_id: RunId, model_id: str, usage: Usage) -> None:
    recording = _Recording(sync)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    step.record_calls(model_id or None, step.llm_calls)
    recording.steps.save(step)
    ledger = sync_cost_ledger(sync)
    total = UsageTotals(**usage)
    added = total.minus(ledger.usage_of_sources([step.id]).get(step.id, UsageTotals()))
    if not added.is_zero():
        ledger.record(
            CostEntry(
                user_id=run.started_by,
                project_id=run.project_id,
                source=CostSource.RUN_STEP,
                source_id=step.id,
                agent_role=ASSISTANCE.agent_role,
                model_id=ModelId(model_id) if model_id else None,
                usage=added,
                occurred_at=utcnow(),
            )
        )


async def note_call(session: AsyncSession, run: Run, tool: str, subject: str | None) -> None:
    """Show a call of a tool in the run as it starts: a note of kind `tool` on its step, and the
    event that a stream of the run sends for it."""
    note = _note_of(tool, subject)
    if note is not None:
        await session.run_sync(_note_call, run.id, note)


def _note_call(sync: Session, run_id: RunId, note: Mapping[str, str]) -> None:
    recording = _Recording(sync)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    notes = [*step.notes, note]
    step.keep_notes(notes)
    step.record_calls(step.model_id, len(notes))
    recording.tell(run, RunEventType.STEP_NOTE, {"step_id": str(step.id), **note}, step.id)
    recording.keep(run)


def _working_step_id(sync: Session, run_id: RunId) -> UUID | None:
    step = run_step_store(sync).last_step_after(run_id, 0)
    return None if step is None else step.id


async def take_arrived(
    session: AsyncSession, run: Run, first: ThreadMessage
) -> list[ThreadMessage]:
    """The messages that came into the run while it works, taken in by its step now: they were
    `pending`, and are `delivered` in the step. `first` is the message that the run replies to."""
    step_id = await session.run_sync(_working_step_id, run.id)
    store = async_thread_message_store(session)
    arrived = [
        message
        for message in await store.reads.pending_messages(run.thread_id)
        if message.run_id == run.id and message.id != first.id
    ]
    await store.deliveries.mark_delivered([message.id for message in arrived], step_id)
    return arrived


async def finish_reply(
    session: AsyncSession, thread: ThreadSnapshot, run: Run, outcome: AssistantOutcome
) -> ThreadMessage:
    """End the run of a reply: its usage and cost, and the reply as a message of the run, with
    the commands that the client runs once. The notes of its calls were written as they were
    made."""
    await async_thread_message_store(session).writes.lock_thread(thread.id)
    await record_cost(session, run, outcome.model_id, outcome.usage)
    await session.run_sync(_finish, run.id, len(outcome.reads.calls) + 1, utcnow())
    return await record_reply(session, thread, outcome.decision, outcome.reads, run_id=run.id)


def _finish(sync: Session, run_id: RunId, calls: int, now: datetime) -> None:
    recording = _Recording(sync)
    run = recording.read(run_id)
    if run is None:
        return
    step = recording.step
    if step is not None:
        step.record_calls(step.model_id, calls)
        step.succeed(now, ())
    step_id = None if step is None else step.id
    ended = {"node": NODE, "step_id": None if step_id is None else str(step_id)}
    recording.tell(run, RunEventType.NODE_END, {**ended, "status": StepStatus.SUCCEEDED}, step_id)
    recording.tell(run, RunEventType.DONE, {"status": RunStatus.SUCCEEDED})
    run.succeed(now)
    recording.keep(run)


async def discard_reply(session: AsyncSession, run: Run) -> None:
    """Remove the run made for a message that turned out to belong to the work of the project: it
    has no reply to show."""
    await async_thread_message_store(session).writes.lock_thread(run.thread_id)
    await session.run_sync(lambda sync: run_store(sync).discard(run.id))


async def fail_reply(session: AsyncSession, run: Run, reason: str) -> None:
    """End the run of a reply that could not be written."""
    await async_thread_message_store(session).writes.lock_thread(run.thread_id)
    await session.run_sync(_fail, run.id, reason, utcnow())


def _fail(sync: Session, run_id: RunId, reason: str, now: datetime) -> None:
    recording = _Recording(sync)
    run = recording.read(run_id)
    if run is None:
        return
    step = recording.step
    if step is not None and step.is_running:
        step.fail(now, reason, ())
    run.fail(now, ErrorCode.ASSISTANT_FAILED, reason)
    recording.tell(run, RunEventType.DONE, {"status": RunStatus.FAILED})
    recording.keep(run)
