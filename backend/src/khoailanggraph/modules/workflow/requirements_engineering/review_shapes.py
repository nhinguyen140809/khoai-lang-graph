"""What the user is shown at a checkpoint: the options and the questions as the review of the
case words them."""

from __future__ import annotations

from typing import NotRequired, TypedDict

from khoailanggraph.modules.workflow.domain.question_source import QuestionSource  # noqa: TC001 - LangGraph reads the annotations of the state at run time
from khoailanggraph.modules.workflow.requirements_engineering.definition_entries import (
    CheckpointOption,
    CheckpointQuestion,
)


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
