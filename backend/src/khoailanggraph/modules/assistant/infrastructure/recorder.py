"""The run of the assistance workflow that a message replied to has.

The assistant replies as a job of the server. Its run starts `running` with one step of the agent
`assistant`, and ends `succeeded` with a note of kind `tool` for each read it made, the usage and
the cost of the reply, the events that a stream of the run would have sent, and the reply as a
message of the run. A client reads it as it reads any run: the agent, its acts, the uses of its
tools and its reply.

The reply is stored as a message of the thread, so it survives a reload and reads like every other
line of the conversation. What deciding about a message cost is kept apart, because no run step
holds it when the message enters the workflow instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import delete, select

from khoailanggraph.modules.assistant.infrastructure.tables import ReplyCostRow
from khoailanggraph.modules.model_access import add_usage, usage_of, zero_usage
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.modules.runs.infrastructure import service as runs_service
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow, RunRow, RunStepRow
from khoailanggraph.modules.threads import (
    ArtifactLink,
    ItemLink,
    MessageAuthor,
    MessageCommand,
    NewMessage,
    async_thread_message_store,
)
from khoailanggraph.modules.workflow import ASSISTANCE, StageName, StepStatus, fit_note
from khoailanggraph.modules.workflow.assistance import definition as assistance
from khoailanggraph.shared.database.json_bytes import json_bytes, read_list
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.infrastructure.schemas import AssistantDecision
    from khoailanggraph.modules.assistant.infrastructure.service import AssistantOutcome
    from khoailanggraph.modules.assistant.infrastructure.tools import ReadLog
    from khoailanggraph.modules.model_access import Usage
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot
    from khoailanggraph.shared.types.aggregate_ids import RunId, UserId

# The only node of the workflow: the definition names it and its stage, and the step is theirs.
NODE = assistance.ASSISTANT_NODE


async def record_reply_cost(
    session: AsyncSession,
    user_id: UserId,
    project: ProjectSnapshot,
    thread: ThreadSnapshot,
    outcome: AssistantOutcome,
) -> None:
    """Keep what the message cost, so the usage view and the budget count it."""
    row = ReplyCostRow(
        user_id=user_id,
        project_id=project.id,
        thread_id=thread.id,
        kind=outcome.decision.kind,
        model_id=outcome.model_id,
        usage_json=json_bytes(dict(outcome.usage)),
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
            agent_role=assistance.ASSISTANT_ROLE,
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


def _stage() -> StageName:
    return StageName(
        next(node["stage"] for node in assistance.DEFINITION["nodes"] if node["id"] == NODE)
    )


def _note_of(name: str, subject: str | None) -> dict[str, str] | None:
    """The note of kind `tool` for a call, in the words of its tool and what it was about; none for
    a tool that the definition does not declare or does not show."""
    tool = assistance.tools().get(name)
    # A tool that the definition does not show to the user leaves no note and sends no event.
    if tool is None or tool.get("visible") is False:
        return None
    text = fit_note(f"{tool['title']}: {subject}" if subject else str(tool["title"]))
    return {"kind": "tool", "tool": name, "text": text, "created_at": utcnow().isoformat()}


def _run_config(language: str) -> dict[str, object]:
    return {
        "models": {},
        "review_checkpoints": [],
        "output_language": language,
        "max_steps": assistance.max_reads() + 1,
        "max_cost_usd": None,
        "parameters": {"max_reads": assistance.max_reads()},
    }


async def start_reply(
    session: AsyncSession, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage
) -> RunRow:
    """Write the run of the assistance workflow that replies to a message, while it works.

    The run is `running` with its one step; `message` is the message of the user, which becomes a
    message of the run. `RunConflictError` says that the thread has an unfinished run of the
    assistance workflow already: the message waits for it.
    """
    project = await projects_facade(session).project_of_any_owner(thread.project_id)
    language = Language.EN if project is None else project.output_language
    now = utcnow()
    stage = _stage()
    run = await runs_service.create_run(
        session,
        thread.id,
        lambda number: RunRow(
            id=new_id(),
            thread_id=thread.id,
            project_id=thread.project_id,
            number=number,
            started_by=user_id,
            workflow_name=ASSISTANCE.name,
            workflow_version=ASSISTANCE.version,
            status=RunStatus.RUNNING,
            current_stage=stage,
            run_config_json=json_bytes(_run_config(language)),
            usage_json=json_bytes(dict(zero_usage())),
            step_count=1,
            started_at=now,
        ),
    )
    await session.flush()
    run.last_event_id = 0
    _begin_step(session, run)
    await session.flush()
    await async_thread_message_store(session).deliveries.attach_to_run([message.id], run.id)
    return run


def _begin_step(session: AsyncSession, run: RunRow) -> None:
    """Add the next step of the run, which is the assistant at work."""
    stage = _stage()
    step = RunStepRow(
        id=new_id(),
        run_id=run.id,
        sequence=run.step_count,
        node=NODE,
        agent_role=NODE,
        stage=stage,
        status=StepStatus.RUNNING,
        usage_json=json_bytes(dict(zero_usage())),
        notes_json=json_bytes([]),
        started_at=utcnow(),
    )
    session.add(step)
    data = {"node": NODE, "step_id": str(step.id), "agent_role": NODE, "stage": stage}
    _add_event(session, run, RunEventType.NODE_START, data, step)


def _add_event(
    session: AsyncSession,
    run: RunRow,
    kind: Literal[
        RunEventType.NODE_START, RunEventType.STEP_NOTE, RunEventType.NODE_END, RunEventType.DONE
    ],
    data: Mapping[str, object],
    step: RunStepRow | None = None,
) -> None:
    """Add the next event of the run, about one of its steps or about the run itself."""
    run.last_event_id += 1
    session.add(
        RunEventRow(
            run_id=run.id,
            sequence=run.last_event_id,
            step_id=step.id if step is not None else None,
            type=kind,
            data_json=json_bytes(data),
        )
    )


async def begin_again(session: AsyncSession, run: RunRow, reason: str) -> None:
    """Reply in a new step: the process that replied stopped in the last one. What that step cost
    stays in the run, and the messages that it took in wait for the new one."""
    lost = await _step_of(session, run)
    if lost is not None:
        lost.status = StepStatus.FAILED
        lost.error = reason
        lost.finished_at = utcnow()
        await async_thread_message_store(session).deliveries.take_back_from_step(lost.id)
        data = {"node": NODE, "step_id": str(lost.id), "status": lost.status}
        _add_event(session, run, RunEventType.NODE_END, data, lost)
    run.step_count += 1
    _begin_step(session, run)
    await session.flush()


async def _step_of(session: AsyncSession, run: RunRow) -> RunStepRow | None:
    """The step that the assistant works in: the last one of the run."""
    return await session.scalar(
        select(RunStepRow)
        .where(RunStepRow.run_id == run.id)
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )


async def record_usage(session: AsyncSession, run: RunRow, model_id: str, usage: Usage) -> Usage:
    """Keep what the step has used until now, and return what the run has: its lost steps too."""
    step = await _step_of(session, run)
    if step is None:
        return usage
    step.model_id = model_id or None
    step.usage_json = json_bytes(dict(usage))
    await session.flush()
    total = zero_usage()
    for stored in await session.scalars(
        select(RunStepRow.usage_json).where(RunStepRow.run_id == run.id)
    ):
        total = add_usage(total, usage_of(stored))
    run.usage_json = json_bytes(dict(total))
    await session.flush()
    return total


async def note_call(session: AsyncSession, run: RunRow, tool: str, subject: str | None) -> None:
    """Show a call of a tool in the run as it starts: a note of kind `tool` on its step, and the
    event that a stream of the run sends for it."""
    step = await _step_of(session, run)
    note = _note_of(tool, subject)
    if step is None or note is None:
        return
    notes: list[object] = [*read_list(step.notes_json), note]
    step.notes_json = json_bytes(notes)
    step.llm_calls = len(notes)
    _add_event(session, run, RunEventType.STEP_NOTE, {"step_id": str(step.id), **note}, step)
    await session.flush()


async def take_arrived(
    session: AsyncSession, run: RunRow, first: ThreadMessage
) -> list[ThreadMessage]:
    """The messages that came into the run while it works, taken in by its step now: they were
    `pending`, and are `delivered` in the step. `first` is the message that the run replies to."""
    step = await _step_of(session, run)
    store = async_thread_message_store(session)
    arrived = [
        message
        for message in await store.reads.pending_messages(run.thread_id)
        if message.run_id == run.id and message.id != first.id
    ]
    await store.deliveries.mark_delivered(
        [message.id for message in arrived], step.id if step is not None else None
    )
    return arrived


async def finish_reply(
    session: AsyncSession, thread: ThreadSnapshot, run: RunRow, outcome: AssistantOutcome
) -> ThreadMessage:
    """End the run of a reply: its usage and cost, and the reply as a message of the run, with
    the commands that the client runs once. The notes of its calls were written as they were
    made."""
    await async_thread_message_store(session).writes.lock_thread(thread.id)
    step = await _step_of(session, run)
    now = utcnow()
    await record_usage(session, run, outcome.model_id, outcome.usage)
    if step is not None:
        step.status = StepStatus.SUCCEEDED
        step.llm_calls = len(outcome.reads.calls) + 1
        step.finished_at = now
    step_id = str(step.id) if step is not None else None
    ended = {"node": NODE, "step_id": step_id, "status": StepStatus.SUCCEEDED}
    _add_event(session, run, RunEventType.NODE_END, ended, step)
    _add_event(session, run, RunEventType.DONE, {"status": RunStatus.SUCCEEDED})
    run.status = RunStatus.SUCCEEDED
    run.finished_at = now
    reply = await record_reply(session, thread, outcome.decision, outcome.reads, run_id=run.id)
    await session.flush()
    return reply


async def discard_reply(session: AsyncSession, run: RunRow) -> None:
    """Remove the run made for a message that turned out to belong to the work of the project: it
    has no reply to show."""
    await async_thread_message_store(session).writes.lock_thread(run.thread_id)
    await session.execute(delete(RunEventRow).where(RunEventRow.run_id == run.id))
    await session.execute(delete(RunStepRow).where(RunStepRow.run_id == run.id))
    await session.delete(run)
    await session.flush()


async def fail_reply(session: AsyncSession, run: RunRow, reason: str) -> None:
    """End the run of a reply that could not be written."""
    await async_thread_message_store(session).writes.lock_thread(run.thread_id)
    step = await _step_of(session, run)
    if step is not None:
        step.status = StepStatus.FAILED
        step.error = reason
        step.finished_at = utcnow()
    run.status = RunStatus.FAILED
    run.error_code = ErrorCode.ASSISTANT_FAILED
    run.error_message = reason
    run.error_stage = run.current_stage
    run.finished_at = utcnow()
    _add_event(session, run, RunEventType.DONE, {"status": RunStatus.FAILED})
    await session.flush()
