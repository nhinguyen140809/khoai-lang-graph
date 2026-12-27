"""After a reply, the older messages of a long thread are summed up by the model of the assistant,
so that its next readers read the summary and the newer messages; the call is paid for like any."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from khoailanggraph.modules.execution.application.replies.thread_summary import (
    ThreadSummaryJob,
    ThreadSummaryStores,
    summarize_thread,
)
from khoailanggraph.modules.runs import MemoryScope, MemorySummary, MemorySummaryStore
from khoailanggraph.modules.threads import (
    MessageAuthor,
    MessageId,
    ThreadMessage,
    ThreadMessageReads,
)
from khoailanggraph.modules.usage import CostEntry, CostSource, SyncCostLedger, UsageTotals
from khoailanggraph.modules.workflow import ASSISTANCE
from khoailanggraph.shared.agents.chat_messages import AssistantMessage, UserMessage
from khoailanggraph.shared.agents.model_client import ModelClient, ReasoningMode
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from pydantic import BaseModel

    from khoailanggraph.modules.model_access import ModelCallHooks
    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.kernel.aggregate_ids import RunId

NOW = datetime(2026, 12, 27, tzinfo=UTC)
THREAD = ThreadId(uuid4())
JOB = ThreadSummaryJob(UserId(uuid4()), ProjectId(uuid4()), THREAD)
SCOPE = MemoryScope(kind=MemoryScopeKind.THREAD, scope_id=THREAD)
# A message of this many characters is this many tokens for the fake model: two of them are more
# than the tail of the thread, and three before the tail are due for the summary.
LONG_MESSAGE_CHARS = 800
CALL_USAGE = UsageTotals(input_tokens=10, output_tokens=5)


def _message(sequence: int) -> ThreadMessage:
    return ThreadMessage(
        id=MessageId(uuid4()),
        thread_id=THREAD,
        sequence=sequence,
        run_id=None,
        author=MessageAuthor.USER,
        agent_role=None,
        content=f"{sequence} " + "x" * LONG_MESSAGE_CHARS,
        delivery=None,
        delivered_in_step_id=None,
        artifact_links=(),
        item_links=(),
        commands=(),
        created_at=NOW,
    )


@dataclass
class InMemoryMessageReads(ThreadMessageReads):
    """The messages of one thread, in order."""

    messages: list[ThreadMessage]

    def message(self, message_id: MessageId) -> ThreadMessage | None:
        return next((message for message in self.messages if message.id == message_id), None)

    def messages_after(self, thread_id: ThreadId, after: MessageId | None) -> list[ThreadMessage]:
        ids = [message.id for message in self.messages]
        start = ids.index(after) + 1 if after in ids else 0
        return [message for message in self.messages[start:] if message.thread_id == thread_id]

    def pending_messages(self, thread_id: ThreadId) -> list[ThreadMessage]:
        return []

    def user_messages_of_run(self, run_id: RunId) -> list[ThreadMessage]:
        return []

    def user_messages_of_step(self, step_id: UUID) -> list[ThreadMessage]:
        return []


@dataclass
class InMemorySummaryStore(MemorySummaryStore):
    """The summaries that were kept, the latest last."""

    kept: list[MemorySummary] = field(default_factory=list)

    def latest(self, scope: MemoryScope) -> MemorySummary | None:
        return next((summary for summary in reversed(self.kept) if summary.scope == scope), None)

    def add(self, summary: MemorySummary) -> None:
        self.kept.append(summary)

    def forget_created_in(self, step_ids: Collection[UUID]) -> None:
        raise NotImplementedError


@dataclass
class InMemoryLedger(SyncCostLedger):
    """The entries that were recorded."""

    entries: list[CostEntry] = field(default_factory=list)

    def record(self, entry: CostEntry) -> None:
        self.entries.append(entry)

    def spent_usd_of_user_in(self, user_id: UserId, start: datetime, end: datetime) -> float:
        raise NotImplementedError

    def usage_of_sources(self, source_ids: Collection[UUID]) -> Mapping[UUID, UsageTotals]:
        raise NotImplementedError


class FakeNoteTaker(ModelClient):
    """A model that answers every turn with `answer`, tells its hooks what the call used, and
    keeps the turns it was asked."""

    def __init__(self, answer: str, hooks: ModelCallHooks) -> None:
        self.answer = answer
        self.hooks = hooks
        self.asked: list[tuple[str, ReasoningMode]] = []

    @property
    def model_id(self) -> ModelId:
        return ModelId("fake:notes")

    @property
    def token_estimator(self) -> TokenEstimator:
        return TokenEstimator(chars_per_token=1)

    def structured[T: BaseModel](
        self,
        messages: Sequence[ChatMessage],
        schema: type[T],
        closed_fields: Sequence[ClosedField],
    ) -> T:
        raise NotImplementedError

    def turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode = ReasoningMode.DEFAULT,
    ) -> AssistantMessage:
        [message] = messages
        assert isinstance(message, UserMessage)
        self.asked.append((message.text, reasoning))
        self.hooks.after_call(self.model_id, CALL_USAGE)
        return AssistantMessage(text=self.answer)


@dataclass
class _Summing:
    """A thread of `count` long messages, and what a summary of it reads and writes."""

    count: int
    answer: str = "Wants: an app to book study rooms."
    messages: list[ThreadMessage] = field(init=False)
    summaries: InMemorySummaryStore = field(default_factory=InMemorySummaryStore)
    ledger: InMemoryLedger = field(default_factory=InMemoryLedger)
    models: list[FakeNoteTaker] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.messages = [_message(sequence) for sequence in range(1, self.count + 1)]

    def bring_up_to_date(self) -> MemorySummary | None:
        stores = ThreadSummaryStores(
            InMemoryMessageReads(self.messages), self.summaries, self.ledger
        )
        return summarize_thread(JOB, stores, self._client, clock=lambda: NOW, new_id=uuid4)

    def _client(self, hooks: ModelCallHooks) -> ModelClient:
        model = FakeNoteTaker(self.answer, hooks)
        self.models.append(model)
        return model


def test_a_short_thread_is_read_word_for_word_and_costs_nothing() -> None:
    summing = _Summing(count=2)

    assert summing.bring_up_to_date() is None
    assert [model.asked for model in summing.models] == [[]]
    assert (summing.summaries.kept, summing.ledger.entries) == ([], [])


def test_the_messages_before_the_tail_are_summed_up_without_reasoning_and_paid_for() -> None:
    summing = _Summing(count=4)

    made = summing.bring_up_to_date()

    assert made is not None
    first, *_, last_due, newest = summing.messages
    assert (made.first_source_id, made.last_source_id) == (first.id, last_due.id)
    assert (made.scope, made.content, made.created_in_step_id) == (SCOPE, summing.answer, None)
    assert made.prompt_version == ASSISTANCE.conversation.summary.prompt_version
    assert summing.summaries.kept == [made]
    [(prompt, reasoning)] = summing.models[0].asked
    assert reasoning is ReasoningMode.OFF
    assert last_due.content in prompt
    assert newest.content not in prompt, "the newest message stays word for word"
    [entry] = summing.ledger.entries
    assert (entry.source, entry.source_id, entry.usage) == (
        CostSource.MEMORY_SUMMARY,
        made.id,
        CALL_USAGE,
    )
    assert (entry.user_id, entry.project_id) == (JOB.user_id, JOB.project_id)


def test_a_later_summary_adds_the_new_messages_to_the_one_before() -> None:
    summing = _Summing(count=4)
    before = summing.bring_up_to_date()
    assert before is not None
    summing.messages += [_message(sequence) for sequence in range(5, 9)]

    after = summing.bring_up_to_date()

    assert after is not None
    assert after.first_source_id == before.first_source_id
    assert after.last_source_id == summing.messages[-2].id
    [(prompt, _reasoning)] = summing.models[-1].asked
    assert before.content in prompt
    assert summing.messages[0].content not in prompt, "a summed-up message is not read again"


def test_a_summary_that_the_model_left_empty_is_not_kept_but_paid_for() -> None:
    summing = _Summing(count=4, answer=" ")

    assert summing.bring_up_to_date() is None
    assert summing.summaries.kept == []
    assert len(summing.ledger.entries) == 1
