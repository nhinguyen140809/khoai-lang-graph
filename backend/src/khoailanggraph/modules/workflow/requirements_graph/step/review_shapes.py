"""What the user is shown at a checkpoint: the options and the questions as the review of the
case words them."""

from __future__ import annotations

from typing import TYPE_CHECKING, NotRequired, TypedDict

from pydantic import TypeAdapter

from khoailanggraph.modules.workflow.domain.question_source import QuestionSource  # noqa: TC001 - LangGraph reads the annotations of the state at run time
from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
    CheckpointOption,
    CheckpointQuestion,
    QuestionAnswer,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


class ReviewOption(CheckpointOption):
    """An option of a checkpoint as the user sees it, with the description and the suggested
    feedback that the review of this case gives it."""

    description: NotRequired[str]
    suggested_feedback: NotRequired[str]


class AskedQuestion(CheckpointQuestion):
    """A question that the user is asked at a checkpoint, and whether the definition or the agent
    asks it."""

    source: NotRequired[QuestionSource]


class CheckpointReview(TypedDict):
    """What the user is asked at a checkpoint: the prompt, the options and the questions."""

    prompt: str
    options: list[ReviewOption]
    questions: list[AskedQuestion]


# The questions of a review and the answers of the user, as their rows keep them.
_ASKED = TypeAdapter(list[AskedQuestion])
_ANSWERS = TypeAdapter(dict[str, QuestionAnswer])


def asked_questions_of(stored: Sequence[Mapping[str, object]]) -> list[AskedQuestion]:
    """The questions of a review, read from the JSON that keeps them."""
    return _ASKED.validate_python([dict(question) for question in stored])


def question_answers_of(stored: Mapping[str, Mapping[str, object]]) -> dict[str, QuestionAnswer]:
    """The answers of the user to the questions of a review, by question, read from the JSON that
    keeps them."""
    return _ANSWERS.validate_python({key: dict(answer) for key, answer in stored.items()})
