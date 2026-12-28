"""The JSON examples in the prompts teach the model what to write, so each one must be valid for
the output model it teaches."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from khoailanggraph.modules.workflow.requirements_graph.outputs import (
    interview_outputs,
    review_outputs,
    validation_outputs,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs import (
    version_1_outputs as outputs,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    persona_draft_for,
)

PROMPTS = Path(outputs.__file__).parent.parent / "prompts"
FENCE = re.compile(r"```json\n(.*?)```", re.DOTALL)


def _examples(name: str) -> list[Any]:
    """The JSON blocks of the Examples section of a prompt."""
    text = (PROMPTS / name).read_text()
    section = text.split("\n## Examples", 1)[1].split("\n# User", 1)[0]
    return [json.loads(block) for block in FENCE.findall(section)]


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("persona_generator.v3.md", review_outputs.PersonasReview),
        ("persona_generator.v5.md", review_outputs.PersonasReview),
        ("persona_generator.v6.md", review_outputs.PersonasReview),
        ("persona_generator.v7.md", review_outputs.PersonasReview),
        ("analyst.v5.md", review_outputs.AnalysisReview),
        ("requirement_engineer.v2.md", review_outputs.SpecificationReview),
        ("requirement_engineer.v3.md", review_outputs.SpecificationReview),
        ("requirement_engineer.v5.md", review_outputs.SpecificationReview),
    ],
)
def test_the_review_example_holds_the_rules_of_its_checkpoint(name: str, model: Any) -> None:
    reviews = [example["review"] for example in _examples(name) if "review" in example]

    assert reviews, f"{name} has no review example"
    for review in reviews:
        model.model_validate(review)


@pytest.mark.parametrize("name", ["persona_generator.v6.md", "requirement_engineer.v3.md"])
def test_an_agent_that_asks_before_it_writes_shows_valid_questions_and_none_in_its_review(
    name: str,
) -> None:
    examples = _examples(name)
    asked = [question for example in examples for question in example.get("questions", [])]

    assert asked, f"{name} has no example of the questions it asks before it writes"
    for question in asked:
        review_outputs.ReviewQuestionOutput.model_validate(question)
    assert all("questions" not in example.get("review", {}) for example in examples)


def test_the_personas_that_the_loop_example_writes_are_accepted_by_their_tool() -> None:
    (call, *_) = _examples("persona_generator.v7.md")
    for persona in call["items"]:
        aspects = [score["aspect"] for score in persona["scores"]]
        persona_draft_for(persona["grounded_in"], aspects, []).model_validate(persona)


def test_the_interviewer_examples_are_valid_turns() -> None:
    turns = _examples("interviewer.v2.md")

    assert len(turns) == 2
    for turn in turns:
        interview_outputs.InterviewerTurnOutput.model_validate(turn)


def test_the_validator_example_has_valid_checks_and_issues() -> None:
    (example,) = _examples("validator.v2.md")

    for check in example["checks"]:
        validation_outputs.ValidationCheckDraft.model_validate(check)
    for issue in example["issues"]:
        validation_outputs.ValidationIssueDraft.model_validate(issue)
