"""The summary of the older messages of a thread, brought up to date after the assistant took a
message, so that the next reader of the thread (the assistant or the intent router) reads the
summary and the newer messages instead of every message.

The summary is written after the reply, in a transaction of its own, so the user never waits for
it; a message that comes first reads the older summary and more messages. The model of the
assistant writes it, with its reasoning off, on the summary prompt that the conversation of the
assistant names. What the call cost goes into the ledger under the id of the summary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.model_access import SummingCallHooks
from khoailanggraph.modules.runs import MemoryScope, MemorySummary
from khoailanggraph.modules.threads import MessageId
from khoailanggraph.modules.usage import CostEntry, CostSource
from khoailanggraph.modules.workflow import ASSISTANCE
from khoailanggraph.shared.agents.memory import (
    MemoryItem,
    MemorySummaryRecord,
    brought_up_to_date,
    view_after_summary,
)
from khoailanggraph.shared.agents.prompt_summarizer import PromptSummarizer
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.model_access import ModelCallHooks
    from khoailanggraph.modules.runs import MemorySummaryStore
    from khoailanggraph.modules.threads import ThreadMessageReads
    from khoailanggraph.modules.usage import SyncCostLedger
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
    from khoailanggraph.shared.time.clock import Clock
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ThreadSummaryJob:
    """A thread whose summary may be due, and the user who pays for the call that makes it."""

    user_id: UserId
    project_id: ProjectId
    thread_id: ThreadId


@dataclass(frozen=True)
class ThreadSummaryStores:
    """What a summary of a thread reads and writes, in one transaction."""

    messages: ThreadMessageReads
    summaries: MemorySummaryStore
    costs: SyncCostLedger


# The client of the model of the assistant, whose calls tell `hooks` what they used.
type SummaryClient = Callable[[ModelCallHooks], ModelClient]


def summarize_thread(
    job: ThreadSummaryJob,
    stores: ThreadSummaryStores,
    client_of: SummaryClient,
    *,
    clock: Clock,
    new_id: IdSource,
) -> MemorySummary | None:
    """Add the messages of the thread that are due to its summary, and keep the new summary; None
    when no message is due yet, or when the model wrote nothing, in which case the readers go on
    reading those messages word for word."""
    scope = MemoryScope(kind=MemoryScopeKind.THREAD, scope_id=job.thread_id)
    latest = stores.summaries.latest(scope)
    after = None if latest is None else MessageId(latest.last_source_id)
    items = [
        MemoryItem(str(message.id), message.history_line())
        for message in stores.messages.messages_after(job.thread_id, after)
    ]
    rules = ASSISTANCE.conversation.summary
    hooks = SummingCallHooks()
    client = client_of(hooks)
    view = view_after_summary(items, _record_of(latest), rules.conversation, client.token_estimator)
    summary_id = new_id()
    made = brought_up_to_date(view, PromptSummarizer(client, ASSISTANCE.thread_summary_prompt()))
    now = clock()
    if not hooks.usage.is_zero():
        stores.costs.record(
            CostEntry(
                user_id=job.user_id,
                project_id=job.project_id,
                source=CostSource.MEMORY_SUMMARY,
                source_id=summary_id,
                agent_role=ASSISTANCE.agent_role,
                model_id=ModelId(client.model_id),
                usage=hooks.usage,
                occurred_at=now,
            )
        )
    if made is None:
        return None
    summary = MemorySummary(
        id=summary_id,
        project_id=job.project_id,
        scope=scope,
        first_source_id=UUID(made.first_source_id),
        last_source_id=UUID(made.last_source_id),
        content=made.content,
        model_id=client.model_id,
        prompt_version=rules.prompt_version,
        created_in_step_id=None,
        created_at=now,
    )
    stores.summaries.add(summary)
    return summary


def _record_of(summary: MemorySummary | None) -> MemorySummaryRecord | None:
    """The summary as the memory of the agents reads it."""
    if summary is None:
        return None
    return MemorySummaryRecord(
        str(summary.first_source_id), str(summary.last_source_id), summary.content
    )
