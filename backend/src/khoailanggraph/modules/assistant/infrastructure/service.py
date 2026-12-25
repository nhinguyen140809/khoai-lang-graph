"""The assistant: classify one message, answer the ones about the application, keep the answer.

The model sees a summary of the project — what it holds, its documents by id, its run settings, the
last messages — and either answers at once or asks to read one thing it is missing: an item, a
document, the last run, the open findings, a trace, a step of the workflow, the month's budget. That
read comes back to it, at most twice, and then it answers.

The answer is stored as a message of the thread, so it survives a reload and reads like every other
line of the conversation. The commands are transient: the client runs them once, from the response.
What each message costs is kept in `assistant_turns`, because no run step holds it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select

from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
from khoailanggraph.modules.assistant.infrastructure.commands import command_lines, kept_commands
from khoailanggraph.modules.assistant.infrastructure.fallback_replies import FALLBACK_REPLIES
from khoailanggraph.modules.assistant.infrastructure.model_calls import (
    MessageCallHooks,
    answered,
    with_words,
)
from khoailanggraph.modules.assistant.infrastructure.schemas import (
    AssistantDecision,
    AssistantStep,
    ToolCall,
)
from khoailanggraph.modules.assistant.infrastructure.tables import ReplyCostRow
from khoailanggraph.modules.assistant.infrastructure.tools import (
    READ_TOOLS,
    ReadLog,
    ToolContext,
    catalog_of,
    known_tools,
    run_tool,
)
from khoailanggraph.modules.model_access import Usage, zero_usage
from khoailanggraph.modules.runs.infrastructure import service as runs_service
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.threads.infrastructure.history import history_line, latest_messages
from khoailanggraph.modules.threads.infrastructure.sequence import add_message
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.modules.workflow import MAIN_WORKFLOW
from khoailanggraph.modules.workflow import prompts as prompt_loader
from khoailanggraph.modules.workflow.assistance import ASSISTANT_RECIPE
from khoailanggraph.modules.workflow.assistance import definition as assistance
from khoailanggraph.shared.agents.context import ContextBuilder
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.assistant.infrastructure.watcher import Watcher
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.settings import AssistantSettings, RunSettings
    from khoailanggraph.shared.types.aggregate_ids import RunId, UserId

logger = structlog.get_logger(__name__)

PROMPTS_PACKAGE = "khoailanggraph.modules.workflow.assistance"
ASSISTANT_PROMPT_VERSION = assistance.prompt_version(assistance.ASSISTANT_ROLE)


async def _project_lines(session: AsyncSession, project: ProjectSnapshot) -> str:
    """The head of the project: what it is called and where its work stands. What it holds, and the
    rest, the assistant reads with its tools."""
    latest = (
        await session.execute(
            select(RunRow.status, RunRow.current_stage)
            .where(
                RunRow.project_id == project.id,
                RunRow.workflow_name == MAIN_WORKFLOW.name,
            )
            .order_by(RunRow.created_at.desc(), RunRow.number.desc())
            .limit(1)
        )
    ).first()
    return "\n".join(
        [
            f"- name: {project.name or 'not named yet'}",
            f"- language of the documents: {project.output_language}",
            "- the latest run: none yet"
            if latest is None
            else f"- the latest run: {latest[0]} at {latest[1]}",
        ]
    )


async def _history(session: AsyncSession, thread: ThreadRow, settings: RunSettings) -> str:
    rows = (await session.scalars(latest_messages(thread.id, settings.history_max_messages))).all()
    limit = settings.history_max_message_chars
    return "\n".join(history_line(row, limit) for row in reversed(rows)) or "(none)"


def _workflow() -> AssistantDecision:
    """The safe answer: a message nothing is certain about enters the workflow and is never lost."""
    return AssistantDecision(kind=DecisionKind.WORKFLOW)


@dataclass(frozen=True)
class AssistantOutcome:
    """What the message came to, and what finding out cost."""

    decision: AssistantDecision
    model_id: str
    usage: Usage
    # What the reads looked at: the references of the answer.
    reads: ReadLog
    # The messages that came while the assistant worked and that it read in a later step.
    arrived: tuple[MessageRow, ...] = ()


async def _finish(
    session: AsyncSession, project: ProjectSnapshot, decision: AssistantDecision | None
) -> AssistantDecision:
    """The decision as it leaves, one path for each kind.

    Only `workflow`, or a message that nothing was decided about, enters the workflow. The others
    are answered here, with the words of the app when the model gave none; refusals open nothing."""
    if decision is None or decision.kind == DecisionKind.WORKFLOW:
        return _workflow()
    words = decision.text.strip() or FALLBACK_REPLIES[decision.kind][project.output_language]
    if decision.kind == DecisionKind.OUT_OF_SCOPE:
        return AssistantDecision(kind=decision.kind, text=words)
    commands = await kept_commands(session, project, decision)
    return decision.model_copy(update={"text": words, "commands": commands})


def _subject_of(call: ToolCall, reads: ReadLog) -> str | None:
    """What the note of a call says it was about: the title of the record that the tool read, or
    the words of the user for a tool that looks for them; never the key of a record."""
    tool = known_tools().get(call.tool)
    if reads.subject:
        return reads.subject
    return call.key if tool is not None and tool.key_is_words else None


async def _take_arrivals(
    watcher: Watcher | None, messages: list[tuple[str, str]], arrivals: list[MessageRow]
) -> None:
    """Add the messages that came since the last step to what the model reads next."""
    if watcher is None:
        return
    for message in await watcher.arrived():
        arrivals.append(message)
        messages.append(("human", f"<new_message>\n{message.content}\n</new_message>"))


@dataclass(frozen=True)
class Asked:
    """A message to decide about, with what it is decided with."""

    project: ProjectSnapshot
    thread: ThreadRow
    content: str
    user_id: UserId
    settings: RunSettings
    limits: AssistantSettings
    clients: ModelClients
    # The configuration of the run that the message would start.
    run_config: RunConfig


async def decide(  # noqa: PLR0914 - older than the rule
    session: AsyncSession, asked: Asked, watcher: Watcher | None = None
) -> AssistantOutcome:
    """Which kind the message is, and for a question about the application, its answer.

    The model may call the tools of the assistance definition, as many times as `max_reads` of it
    allows; after that it answers from what it has. A message that comes into the run meanwhile is
    read in the next step, through `watcher`. Anything a provider does with the
    tools that this code does not expect ends the same way as a failure: the message enters the
    workflow, where it is never lost.
    """
    project, thread, content = asked.project, asked.thread, asked.content
    prompt = prompt_loader.load_cached(
        PROMPTS_PACKAGE, assistance.ASSISTANT_ROLE, ASSISTANT_PROMPT_VERSION
    )
    # The role map of a run, read at call time: `assistant` resolves through it, so a test or a
    # script that replaces the map with scripted models answers here too.
    models = runs_service.role_models()
    call_hooks = MessageCallHooks()
    model = asked.clients.of_role(assistance.ASSISTANT_ROLE, models, call_hooks)
    sections = ASSISTANT_RECIPE.sections_of(
        {
            "output_language": project.output_language.english_name,
            "project": await _project_lines(session, project),
            "history": await _history(session, thread, asked.settings),
            "tools": catalog_of(READ_TOOLS, asked.limits),
            "commands": command_lines(),
            "max_reads": str(assistance.max_reads()),
            "message": content,
        }
    )
    built = ContextBuilder(model.token_estimator).build(sections, ASSISTANT_RECIPE.name)
    built.check_order(prompt.system + prompt.user)
    messages = prompt_loader.assemble_prompt(prompt, built.texts)
    budget = asked.settings.default_monthly_budget_usd
    context = ToolContext(session, project, asked.user_id, budget, asked.run_config, asked.limits)
    reads_allowed = assistance.max_reads()
    work = _Work(model.model_id, call_hooks, time.monotonic(), context.reads)
    arrivals = work.arrivals
    try:
        while len(context.reads.calls) < reads_allowed:
            await _take_arrivals(watcher, messages, arrivals)
            step = await answered(AssistantStep, model, messages)
            await _tell_usage(watcher, work)
            if not step.tool_calls:
                answer = await with_words(step.answer, model, messages)
                await _tell_usage(watcher, work)
                return _outcome(await _finish(session, project, answer), work)
            # The calls of a step are independent, so one call of the model asked for all of them;
            # they run one after another on the session, and only the ones the limit still allows.
            room = reads_allowed - len(context.reads.calls)
            results: list[str] = []
            for call in step.tool_calls[:room]:
                context.reads.calls.append((call.tool, call.key))
                context.reads.subject = None
                result = await run_tool(call.tool, context, call.key)
                if watcher is not None:
                    await watcher.called(call.tool, _subject_of(call, context.reads))
                results.append(f'<tool_result tool="{call.tool}">\n{result}\n</tool_result>')
            messages.append(("human", "\n".join(results)))
        await _take_arrivals(watcher, messages, arrivals)
        last = await answered(AssistantDecision, model, messages)
        await _tell_usage(watcher, work)
        final = await with_words(last, model, messages)
        await _tell_usage(watcher, work)
    except Exception as exc:  # a provider that fails must not lose the message  # noqa: BLE001 - older than the rule
        logger.warning(
            "assistant decision failed; the message goes to the workflow",
            error=f"{type(exc).__name__}: {str(exc)[:200]}",
        )
        return _outcome(_workflow(), work)
    return _outcome(await _finish(session, project, final), work)


@dataclass
class _Work:
    """What a message cost the assistant while it decided, and what it looked at on the way."""

    model_id: str
    call_hooks: MessageCallHooks
    started: float
    reads: ReadLog
    arrivals: list[MessageRow] = field(default_factory=list)


def _usage_of(work: _Work) -> Usage:
    elapsed_ms = int((time.monotonic() - work.started) * 1000)
    if not work.model_id:
        return zero_usage()
    return Usage({**work.call_hooks.usage, "duration_ms": elapsed_ms})


async def _tell_usage(watcher: Watcher | None, work: _Work) -> None:
    if watcher is not None:
        await watcher.spent(work.model_id, _usage_of(work))


def _outcome(decision: AssistantDecision, work: _Work) -> AssistantOutcome:
    usage = _usage_of(work)
    return AssistantOutcome(
        decision=decision,
        model_id=work.model_id,
        usage=usage,
        reads=work.reads,
        arrived=tuple(work.arrivals),
    )


async def record_reply_cost(
    session: AsyncSession,
    user_id: UserId,
    project: ProjectSnapshot,
    thread: ThreadRow,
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
    thread: ThreadRow,
    decision: AssistantDecision,
    reads: ReadLog,
    run_id: RunId | None = None,
) -> MessageRow:
    """The answer as a message of the thread, so it reads with the other lines after a reload.

    It names the documents and items that were read to answer, as the messages of the agents name
    what they were written from.
    """
    row = await add_message(
        session,
        thread.id,
        lambda sequence: MessageRow(
            thread_id=thread.id,
            sequence=sequence,
            run_id=run_id,
            author="agent",
            agent_role=assistance.ASSISTANT_ROLE,
            content=decision.text,
            artifact_refs_json=json_bytes(list(reads.artifacts.values())),
            item_refs_json=json_bytes(list(reads.items.values())),
            commands_json=json_bytes(
                [command.model_dump(mode="json") for command in decision.commands]
            ),
        ),
    )
    thread.last_message_at = utcnow()
    await session.flush()
    return row
