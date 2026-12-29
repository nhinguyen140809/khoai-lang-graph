"""The tools with which an agent reads what the user decided and asks the user inside its loop."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from khoailanggraph.modules.workflow import (
    DecisionLedger,
    DecisionLedgerEntry,
    DecisionRequest,
    QuestionSource,
    UserDecision,
    UserDecisions,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.tools.decision_tools import (
    UserAsks,
    ask_user,
    decisions_overview,
    decisions_read,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode

NOW = datetime(2026, 12, 27, tzinfo=UTC)
RUN_ID = "run-1"
ROOMS = {"key": "rooms", "label": "Group rooms", "requires_text": False}
DESKS = {"key": "desks", "label": "Single desks", "requires_text": False}
WINDOW = {
    "key": "booking_window",
    "kind": "single_select",
    "prompt": "How far ahead may a student book a room?",
    "choices": [{"key": "week", "label": "One week"}, {"key": "day", "label": "One day"}],
    "default_choice_keys": ["week"],
}


def _entry(answer: dict[str, object] | None, *, superseded: bool = False) -> DecisionLedgerEntry:
    question = {
        "key": "space",
        "type": "single_select",
        "prompt": "Which spaces can be booked?",
        "required": True,
        "choices": [ROOMS, DESKS],
        "min_selected": 1,
        "max_selected": 1,
        "default_answer": {"choice_keys": ["rooms"], "text": None, "number": None},
        "source": QuestionSource.AGENT,
    }
    return DecisionLedgerEntry(
        question_key="space",
        question=question,
        answer=answer,
        asked_at=node_ids.REQUIREMENT_ENGINEER,
        run_id=RUN_ID,
        decided_at=NOW,
        superseded=superseded,
    )


@dataclass
class InMemoryDecisionLedger(DecisionLedger):
    entries: list[DecisionLedgerEntry] = field(default_factory=list)

    def entries_of_project(self, run_id: str) -> list[DecisionLedgerEntry]:
        return list(self.entries)


@dataclass
class FakeUserDecisions(UserDecisions):
    """Answers every request with the same answers, and keeps what it was asked."""

    answers: dict[str, dict[str, object]]
    feedback: str = ""
    asked: list[DecisionRequest] = field(default_factory=list)

    def decision_on(self, request: DecisionRequest) -> UserDecision:
        self.asked.append(request)
        return UserDecision(
            decision_id="decision-1", option="", feedback=self.feedback, answers=self.answers
        )


def _asks(
    *entries: DecisionLedgerEntry,
    decisions: UserDecisions | None = None,
    stops_for_user: bool = True,
) -> UserAsks:
    return UserAsks(
        RUN_ID,
        node_ids.REQUIREMENT_ENGINEER,
        stops_for_user,
        InMemoryDecisionLedger(list(entries)),
        decisions,
    )


def test_the_overview_lists_the_answers_that_hold() -> None:
    desks: dict[str, object] = {"choice_keys": ["desks"], "text": None, "number": None}
    tool = decisions_overview(_asks(_entry(desks), _entry(None, superseded=True)), "overview")

    assert tool.invoke({}) == "- space: Which spaces can be booked? Single desks"


def test_the_overview_says_when_nothing_was_decided() -> None:
    tool = decisions_overview(_asks(), "overview")

    assert "no question" in tool.invoke({})


def test_a_read_gives_every_answer_with_whether_it_holds_and_names_unknown_keys() -> None:
    desks: dict[str, object] = {"choice_keys": ["desks"], "text": None, "number": None}
    tool = decisions_read(_asks(_entry(desks), _entry(None, superseded=True)), "read", 5)

    text = tool.invoke({"keys": ["space", "colour"]})

    assert "Choices: rooms (Group rooms), desks (Single desks)" in text
    assert "Answer: Single desks\n" in text
    assert "Still holds: yes" in text
    assert "Still holds: no" in text
    assert "Group rooms (left by the user, so the default holds)" in text
    assert "colour" in text


def test_a_read_of_keys_that_name_no_question_fails() -> None:
    tool = decisions_read(_asks(), "read", 5)

    with pytest.raises(ToolError) as raised:
        tool.invoke({"keys": ["colour"]})

    assert raised.value.code is ToolErrorCode.NOT_FOUND


def test_asking_puts_the_questions_to_the_user_and_returns_the_answers() -> None:
    decisions = FakeUserDecisions(
        {"booking_window": {"choice_keys": ["day"], "text": None, "number": None}},
        feedback="Keep it short.",
    )
    tool = ask_user(_asks(decisions=decisions), "ask")

    text = tool.invoke({"questions": [WINDOW]})

    [request] = decisions.asked
    assert request.node == node_ids.REQUIREMENT_ENGINEER
    assert [question["key"] for question in request.questions] == ["booking_window"]
    assert "- booking_window: How far ahead may a student book a room? One day" in text
    assert "Keep it short." in text


def test_a_question_that_the_user_left_keeps_its_default() -> None:
    tool = ask_user(_asks(decisions=FakeUserDecisions({})), "ask")

    text = tool.invoke({"questions": [WINDOW]})

    assert "One week (left by the user, so the default holds)" in text


@pytest.mark.parametrize("stops_for_user", [False, True])
def test_a_run_that_does_not_stop_or_cannot_ask_takes_the_defaults(*, stops_for_user: bool) -> None:
    decisions = None if stops_for_user else FakeUserDecisions({})
    tool = ask_user(_asks(decisions=decisions, stops_for_user=stops_for_user), "ask")

    text = tool.invoke({"questions": [WINDOW]})

    assert "nobody was asked" in text
    assert "One week (left by the user, so the default holds)" in text
    assert decisions is None or decisions.asked == []


def test_a_question_that_breaks_the_rules_is_refused_by_its_key() -> None:
    lonely = {**WINDOW, "choices": [{"key": "week", "label": "One week"}]}
    tool = ask_user(_asks(decisions=FakeUserDecisions({})), "ask")

    with pytest.raises(ToolError) as raised:
        tool.invoke({"questions": [lonely]})

    assert raised.value.code is ToolErrorCode.INVALID_ARGUMENT
    assert "booking_window" in str(raised.value)


def test_asking_runs_only_alone_in_its_turn_and_is_never_replayed() -> None:
    tool = ask_user(_asks(), "ask")

    assert (tool.alone, tool.recorded) == (True, False)
