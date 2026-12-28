"""What a step reads of a long interview, or of many recaps: the summary of the older part, made
by the model of the role when it is due, and the newest part word for word."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.modules.workflow import MemorySummaries, RecapRecord, SummaryScope
from khoailanggraph.modules.workflow.application.ports import RunModelClients
from khoailanggraph.modules.workflow.domain.role_memory import SummaryRules
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.step.conversation_memory import recalled
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import (
    TaskBrief,
    recaps_summed_up,
)
from khoailanggraph.shared.agents.chat_messages import AssistantMessage, UserMessage
from khoailanggraph.shared.agents.memory import ConversationRules, MemoryItem, MemorySummaryRecord
from khoailanggraph.shared.agents.model_client import ModelClient, ReasoningMode
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.kernel.step_recap import RecapItem, StepReason, StepRecap
from khoailanggraph.shared.types.model_id import ModelId
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.modules.workflow import RunContext
    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField

INTERVIEWER = AgentRole("interviewer")
ANALYST = AgentRole("analyst")
INTERVIEW = SummaryScope(MemoryScopeKind.INTERVIEW, str(uuid4()))
# Eight characters are always read word for word; five more may wait for the summary.
SHORT_RULES = SummaryRules(ConversationRules(8, 5), 1)


class FakeNoteTaker(ModelClient):
    """A model that answers every turn with `answer`, and keeps the turns it was asked."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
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
        assert not tools
        [message] = messages
        assert isinstance(message, UserMessage)
        self.asked.append((message.text, reasoning))
        return AssistantMessage(text=self.answer)


class FakeModelClients(RunModelClients):
    def __init__(self, model: ModelClient) -> None:
        self._model = model

    def client_of(self, agent: AgentRole) -> ModelClient:
        return self._model

    def client_of_model(self, model_id: ModelId | None) -> ModelClient:
        return self._model


class InMemorySummaries(MemorySummaries):
    def __init__(self, kept: dict[SummaryScope, MemorySummaryRecord] | None = None) -> None:
        self.kept = kept or {}

    def latest_summary(self, scope: SummaryScope) -> MemorySummaryRecord | None:
        return self.kept.get(scope)


def _context(model: ModelClient, summaries: MemorySummaries | None) -> RunContext:
    return replace(
        fake_run_context(), model_clients=FakeModelClients(model), memory_summaries=summaries
    )


def _turns(*texts: str) -> list[MemoryItem]:
    return [MemoryItem(f"m{number}", text) for number, text in enumerate(texts, start=1)]


def _ids(items: Sequence[MemoryItem]) -> list[str]:
    return [item.source_id for item in items]


def test_a_run_without_summaries_reads_every_turn_word_for_word() -> None:
    model = FakeNoteTaker("notes")
    turns = _turns("aaaa", "bbbb", "cccc", "dddd")

    memory = recalled(
        _context(model, None), INTERVIEWER, INTERVIEW, turns, SHORT_RULES, makes_summary=True
    )

    assert (memory.summary, _ids(memory.word_for_word), memory.made) == ("", _ids(turns), None)
    assert model.asked == []


def test_the_due_turns_are_summed_up_by_the_model_of_the_role_with_its_reasoning_off() -> None:
    model = FakeNoteTaker("The persona books on Sundays (m1).")
    turns = _turns("m1 persona: I book on Sundays.", "aaaa", "bbbb", "cccc")

    memory = recalled(
        _context(model, InMemorySummaries()),
        INTERVIEWER,
        INTERVIEW,
        turns,
        SHORT_RULES,
        makes_summary=True,
    )

    assert memory.summary == "The persona books on Sundays (m1)."
    assert _ids(memory.word_for_word) == ["m3", "m4"]
    assert memory.made is not None
    assert memory.made.scope == INTERVIEW
    assert memory.made.summary == MemorySummaryRecord("m1", "m2", memory.summary)
    assert (memory.made.model_id, memory.made.prompt_version) == ("fake:notes", 1)
    [(prompt, reasoning)] = model.asked
    assert "m1 persona: I book on Sundays." in prompt
    assert reasoning is ReasoningMode.OFF


def test_a_role_that_makes_no_summary_reads_the_latest_and_every_turn_after_it() -> None:
    model = FakeNoteTaker("notes")
    turns = _turns("aaaa", "bbbb", "cccc", "dddd", "eeee")
    summaries = InMemorySummaries({INTERVIEW: MemorySummaryRecord("m1", "m1", "a said")})

    memory = recalled(
        _context(model, summaries), INTERVIEWER, INTERVIEW, turns, SHORT_RULES, makes_summary=False
    )

    assert (memory.summary, _ids(memory.word_for_word), memory.made) == (
        "a said",
        ["m2", "m3", "m4", "m5"],
        None,
    )
    assert model.asked == []


def _recap_record(sequence: int) -> RecapRecord:
    items = tuple(RecapItem(f"REQ-{sequence}{number:02}", "x" * 30) for number in range(10))
    recap = StepRecap(reason=StepReason.REWORK, iteration=sequence, created=items)
    return RecapRecord(
        step_id=str(uuid4()),
        agent_role=ANALYST,
        sequence=sequence,
        in_this_run=True,
        recap=recap,
    )


def test_the_older_recaps_past_the_limit_of_the_role_are_read_as_their_summary() -> None:
    rules = latest_definition().roles.memory_of(ANALYST).recap_summary
    assert rules is not None
    model = FakeNoteTaker("Round 1 wrote REQ-100 to REQ-109.")
    recaps = [_recap_record(sequence) for sequence in range(1, 11)]
    context = _context(model, InMemorySummaries())

    brief, made = recaps_summed_up(TaskBrief(recaps=recaps), node_ids.ANALYST, context)

    assert made is not None
    assert made.scope == SummaryScope(MemoryScopeKind.ROLE_RUN, context.run_id, ANALYST)
    assert made.summary.first_source_id == recaps[0]["step_id"]
    assert brief.recap_summary == "Round 1 wrote REQ-100 to REQ-109."
    assert brief.recaps == recaps[-len(brief.recaps) :]
    assert len(brief.recaps) < len(recaps)
    told = brief.instruction()
    assert "What the steps before those did, in short:" in told
    assert told.endswith("Round 1 wrote REQ-100 to REQ-109.")


def test_a_role_that_sums_up_no_recap_reads_them_all() -> None:
    model = FakeNoteTaker("notes")
    recaps = [_recap_record(sequence) for sequence in range(1, 11)]

    brief, made = recaps_summed_up(
        TaskBrief(recaps=recaps), node_ids.PLANNER, _context(model, InMemorySummaries())
    )

    assert (brief.recaps, brief.recap_summary, made) == (recaps, "", None)
    assert model.asked == []


def test_the_interview_and_the_recaps_of_the_reading_roles_are_summed_up() -> None:
    roles = latest_definition().roles
    talking = [role for role in roles.agent_roles() if roles.conversation_of(role) is not None]
    readers = [role for role in roles.agent_roles() if roles.memory_of(role).recap_summary]

    assert talking == [INTERVIEWER, AgentRole("persona_agent")]
    for role in talking:
        conversation = roles.conversation_of(role)
        assert conversation is not None
        assert conversation.kind is MemoryScopeKind.INTERVIEW
    assert ANALYST in readers
    assert AgentRole("validator") in readers
