"""What a step reads of the ledger of decisions: the answers that still hold, after what the user
wrote at the review, each once."""

from __future__ import annotations

from datetime import UTC, datetime

from khoailanggraph.modules.workflow import DecisionLedgerEntry, QuestionSource
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.step.decision_ledger import ledger_lines
from khoailanggraph.modules.workflow.requirements_graph.step.review import answered_outcome
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
    asked_questions_of,
)
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import TaskBrief

NOW = datetime(2026, 12, 27, tzinfo=UTC)
ROOMS = {"key": "rooms", "label": "Group rooms", "requires_text": False}
DESKS = {"key": "desks", "label": "Single desks", "requires_text": False}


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
        asked_at=node_ids.CHECKPOINT_SPEC,
        run_id="run-1",
        decided_at=NOW,
        superseded=superseded,
    )


def test_the_answers_that_hold_are_listed_with_their_key() -> None:
    desks: dict[str, object] = {"choice_keys": ["desks"], "text": None, "number": None}

    lines = ledger_lines([_entry(desks), _entry(None, superseded=True)])

    assert lines == "- space: Which spaces can be booked? Single desks"


def test_a_question_that_the_user_left_counts_as_its_default() -> None:
    assert ledger_lines([_entry(None)]) == "- space: Which spaces can be booked? Group rooms"


def test_a_step_reads_the_words_of_the_review_then_the_ledger_and_no_answer_twice() -> None:
    entry = _entry(None)
    asked = asked_questions_of([entry["question"]])
    outcome = answered_outcome(
        node_ids.CHECKPOINT_SPEC, "revise", "Add the evening hours.", asked, {}
    )
    brief = TaskBrief(outcomes=[outcome], ledger=[entry])

    told = brief.decisions(node_ids.CHECKPOINT_SPEC)

    assert told.startswith("Add the evening hours.")
    assert told.count("Group rooms") == 1
