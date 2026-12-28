"""The assistant: classify one message, and answer the ones about the application.

The model sees the head of the project (what it is called and where its work stands) and the last
messages, and works in a loop of tool calls: it hands in its decision at once, or first reads what
it is missing: an item, a document, the last run, the open findings, a trace, a step of the
workflow, the month's budget. It reads at most as many times as the assistance workflow allows,
and then it hands in.

The commands of an answer are transient: the client runs them once, from the response.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.assistant.application.answers import AssistantDecision
from khoailanggraph.modules.assistant.application.command_checks import kept_commands
from khoailanggraph.modules.assistant.application.reply_outcome import AssistantOutcome
from khoailanggraph.modules.assistant.application.reply_tools import ReplyReads, answer_tool
from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
from khoailanggraph.modules.assistant.domain.fallback_replies import FALLBACK_REPLIES
from khoailanggraph.modules.model_access import SummingCallHooks
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.modules.workflow import ASSISTANCE, assemble_prompt, command_catalog
from khoailanggraph.shared.agents.context import EMPTY_INPUT, ContextBuilder, Stability
from khoailanggraph.shared.agents.loop import AgentLoop, LoopLimits
from khoailanggraph.shared.time.clock import MILLISECONDS_PER_SECOND

if TYPE_CHECKING:
    from khoailanggraph.modules.assistant.application.ports import ReplyContext
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.assistant.application.watcher import Watcher
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.threads import ThreadMessage
    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.time.clock import MonotonicClock

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ReplyRequest:
    """A message to decide about, in its project, the clients of the models that decide, and the
    clock that measures how long the decision takes."""

    project: ProjectSnapshot
    content: str
    clients: ModelClients
    clock: MonotonicClock


def command_lines() -> str:
    """The commands the client can run, one line each, as the model reads them."""
    return "\n".join(
        f"- `{key}` (needs {entry['needs']}): {entry['description']}"
        for key, entry in command_catalog().items()
    )


def _workflow() -> AssistantDecision:
    """The safe answer: a message nothing is certain about enters the workflow and is never lost."""
    return AssistantDecision(kind=DecisionKind.WORKFLOW)


async def _finish(
    context: ReplyContext, project: ProjectSnapshot, decision: AssistantDecision | None
) -> AssistantDecision:
    """The decision as it leaves, one path for each kind.

    Only `workflow`, or a message that nothing was decided about, enters the workflow. The others
    are answered here, with the words of the app when the model gave none; refusals open nothing."""
    if decision is None or decision.kind == DecisionKind.WORKFLOW:
        return _workflow()
    words = decision.text.strip() or FALLBACK_REPLIES[decision.kind][project.output_language]
    if decision.kind == DecisionKind.OUT_OF_SCOPE:
        return AssistantDecision(kind=decision.kind, text=words)
    commands = await kept_commands(decision, project.id, context.command_targets)
    return decision.model_copy(update={"text": words, "commands": commands})


async def decide(
    request: ReplyRequest, context: ReplyContext, watcher: Watcher | None = None
) -> AssistantOutcome:
    """Which kind the message is, and for a question about the application, its answer.

    The model reads with the tools of the assistance definition, as many times as `max_reads` of
    it allows, and hands in its decision with a tool; a message that comes into the run meanwhile
    is read with the result of the next read, through `watcher`. Anything a provider does that this
    code does not expect ends the same way as a failure: the message enters the workflow, where it
    is never lost.
    """
    answer_loop = ASSISTANCE.answer_loop
    call_hooks = SummingCallHooks()
    model = request.clients.of_role(ASSISTANCE.agent_role, context.role_models(), call_hooks)
    messages = await _prompt_messages(request, context, model)
    work = _Work(model.model_id, call_hooks, request.clock, request.clock(), context.reads)
    reads = ReplyReads(
        context, watcher, asyncio.get_running_loop(), lambda: _tell_usage(watcher, work)
    )
    work.arrivals = reads.arrivals
    offered: list[AssistantDecision] = []
    tools = [
        *(reads.tool_of(spec) for spec in context.read_tools()),
        answer_tool(answer_loop, offered),
    ]
    # The answer takes one turn more than the reads, which may all come in one turn.
    limits = LoopLimits(answer_loop.max_reads + 1, answer_loop.max_reads)
    try:
        await reads.take_arrivals(messages)
        outcome = await asyncio.to_thread(
            AgentLoop(model, tools, limits, answer_loop.words).run, messages
        )
        await _tell_usage(watcher, work)
    except Exception as exc:  # a provider that fails must not lose the message  # noqa: BLE001 - older than the rule
        logger.warning(
            "assistant decision failed; the message goes to the workflow",
            error=f"{type(exc).__name__}: {str(exc)[:200]}",
        )
        return _outcome(_workflow(), work)
    handed_in = outcome.handed_in
    decision = handed_in if isinstance(handed_in, AssistantDecision) else None
    if decision is None and offered:
        decision = offered[-1]
    return _outcome(await _finish(context, request.project, decision), work)


async def _prompt_messages(
    request: ReplyRequest, context: ReplyContext, model: ModelClient
) -> list[ChatMessage]:
    """The prompt of the assistant for the message: the head of the project, the thread before it,
    the commands and the message."""
    prompt = ASSISTANCE.agent_prompt()
    recipe = ASSISTANCE.context_recipe
    history = await context.history()
    sections = recipe.sections_of(
        {
            "output_language": request.project.output_language.english_name,
            "project": await context.project_head(),
            "history_summary": history.summary or EMPTY_INPUT,
            "history": history.recent or EMPTY_INPUT,
            "commands": command_lines(),
            "max_reads": str(ASSISTANCE.answer_loop.max_reads),
            "message": request.content,
        }
    )
    built = ContextBuilder(model.token_estimator).build(sections, recipe.name)
    built.check_order(prompt.system + prompt.user)
    return assemble_prompt(prompt, built.texts, built.last_section_of(Stability.SLOW))


@dataclass
class _Work:
    """What a message cost the assistant while it decided, and what it looked at on the way."""

    model_id: str
    call_hooks: SummingCallHooks
    # The clock of the decision, and its time when the decision began.
    clock: MonotonicClock
    started: float
    reads: ReadLog
    arrivals: list[ThreadMessage] = field(default_factory=list)


def _usage_of(work: _Work) -> UsageTotals:
    elapsed = int((work.clock() - work.started) * MILLISECONDS_PER_SECOND)
    if not work.model_id:
        return UsageTotals()
    return replace(work.call_hooks.usage, duration_ms=elapsed)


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
