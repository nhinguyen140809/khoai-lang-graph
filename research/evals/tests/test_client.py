"""The scripted user answers a review as the case says, and otherwise takes the proposal."""

from __future__ import annotations

from builders import case
from khoailanggraph_evals.cases import Answer
from khoailanggraph_evals.client import answer_to, decision_on

QUESTION = {
    "key": "q1",
    "prompt": "Who pays?",
    "choices": [{"key": "a"}, {"key": "other", "requires_text": True}],
}
INTERRUPT = {
    "id": "i1",
    "node": "checkpoint_spec",
    "options": [{"key": "ok", "is_default": True}, {"key": "not_ok", "is_default": False}],
    "questions": [QUESTION, {"key": "q2", "prompt": "How many?", "choices": []}],
}


def test_a_visit_without_a_decision_takes_the_proposal():
    assert decision_on(case(), INTERRUPT, 1) == {"interrupt_id": "i1", "option": "ok"}


def test_a_decision_holds_for_its_visit_only():
    scripted = {"checkpoint": "checkpoint_spec", "visit": 2, "option": "not_ok", "feedback": "No."}
    of = case(decisions=[scripted])
    assert decision_on(of, INTERRUPT, 1)["option"] == "ok"
    assert decision_on(of, INTERRUPT, 2) == {
        "interrupt_id": "i1",
        "option": "not_ok",
        "feedback": "No.",
        "answers": {},
    }


def test_a_question_without_an_answer_is_left_to_the_app():
    answers = [{"question": "who PAYS", "text": "The club."}]
    of = case(decisions=[{"checkpoint": "checkpoint_spec", "answers": answers}])
    assert decision_on(of, INTERRUPT, 1)["answers"] == {
        "q1": {"choice_keys": ["other"], "text": "The club."}
    }


def test_the_first_answer_that_matches_is_given():
    answers = [Answer(question="many", text="5"), Answer(question=".", text="No idea.")]
    assert answer_to(QUESTION, answers) == {"choice_keys": ["other"], "text": "No idea."}
