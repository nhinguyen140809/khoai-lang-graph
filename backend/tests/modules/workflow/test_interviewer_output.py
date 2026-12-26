"""The turn of the interviewer: a question, or a stop with a summary and a report."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
)


def test_a_question_has_neither_a_summary_nor_a_report() -> None:
    turn = InterviewerTurnOutput(
        question="How do you book a session today?", question_kind="opening"
    )

    assert turn.stop is False
    assert turn.summary is None
    assert turn.report is None


def test_a_stop_comes_with_a_summary_and_a_report() -> None:
    turn = InterviewerTurnOutput(
        question="",
        stop=True,
        summary="A commuter student who wants a spot quickly.",
        report="I finished talking with Minh, who cares most about finding a spot fast.",
        top_findings=["He waits weeks for an answer from a mentor."],
    )

    assert turn.stop is True
    assert turn.report is not None


def test_a_stop_without_findings_is_accepted() -> None:
    """A list of findings is not worth the interview: the summary already says what was heard."""
    turn = InterviewerTurnOutput(question="", stop=True, summary="A student.", report="Done.")

    assert turn.top_findings == []


@pytest.mark.parametrize(
    ("fields", "missing"),
    [
        ({"summary": "A student.", "top_findings": ["x"]}, "report"),
        ({"report": "I finished the interview.", "top_findings": ["x"]}, "summary"),
        ({"summary": "A student.", "report": "  ", "top_findings": ["x"]}, "report"),
    ],
)
def test_a_stop_without_its_summary_or_its_report_is_refused(
    fields: dict[str, object], missing: str
) -> None:
    with pytest.raises(ValidationError, match=missing):
        InterviewerTurnOutput.model_validate({"question": "", "stop": True, **fields})
