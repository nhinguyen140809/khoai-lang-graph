"""A loop hands in only the findings that the user still wants to read; what the agent did, the
user read while it worked."""

from __future__ import annotations

from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    MinerOutput,
    MinerSubmission,
)

REPORT = "The survey speaks of parking."
DOING = {"kind": "doing", "text": "I read the survey."}
FINDING = {"kind": "finding", "text": "Nobody says how long a spot stays free."}


def test_a_hand_in_keeps_only_its_findings() -> None:
    submission = MinerSubmission.model_validate({"report": REPORT, "notes": [DOING, FINDING]})

    assert submission.first_notes(5) == [FINDING]


def test_a_hand_in_without_a_finding_has_no_note() -> None:
    assert MinerSubmission.model_validate({"report": REPORT}).first_notes(5) == []


def test_an_answer_of_one_call_still_tells_what_the_agent_did() -> None:
    output = MinerOutput.model_validate(
        {"report": REPORT, "notes": [DOING, FINDING], "observations": []}
    )

    assert output.first_notes(5) == [DOING, FINDING]
