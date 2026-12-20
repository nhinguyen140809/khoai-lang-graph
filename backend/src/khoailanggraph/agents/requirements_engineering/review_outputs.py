"""What an agent writes for the user to answer: the review that follows its step, and the
questions that the planner asks before it writes the plan."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, create_model

from khoailanggraph.agents.requirements_engineering import definition as workflow_definition
from khoailanggraph.agents.requirements_engineering.output_parts import (
    NarratedOutput,
    OutputModel,
    Report,
)
from khoailanggraph.agents.requirements_engineering.review import (
    CHOICE_LENGTH,
    DESCRIPTION_LENGTH,
    FEEDBACK_LENGTH,
    LABEL_LENGTH,
    MAX_CHOICES,
    MAX_QUESTIONS,
    MIN_CHOICES,
    PROMPT_LENGTH,
    QUESTION_LENGTH,
)

# The number of choices of a selection, as the descriptions say it.
_CHOICES = f"{MIN_CHOICES} to {MAX_CHOICES}"


class ReviewOptionOutput(OutputModel):
    """What a node suggests for one answer of the review after it."""

    key: str = Field(description="The key of one option of the review, as it is given to you.")
    label: str | None = Field(
        default=None,
        description=(
            f"What the option says in this case, at most {LABEL_LENGTH} characters, in the output "
            "language, "
            "in plain text. Leave it out to keep the usual words."
        ),
    )
    description: str | None = Field(
        default=None,
        description=(
            "What happens if the user picks this option, in one sentence of at most "
            f"{DESCRIPTION_LENGTH} characters, in the output language, in plain text, for "
            "example which conflicts the "
            "analysis will settle. Leave it out when the label already says it."
        ),
    )
    suggested_feedback: str | None = Field(
        default=None,
        description=(
            "Only for an option that asks the user for feedback: what the user would most likely "
            f"say, at most {FEEDBACK_LENGTH} characters, written as the user speaking, in the "
            "output language, "
            "in plain text, so that one click sends it. Leave it out for an option that asks for "
            "none."
        ),
    )


class ReviewChoiceOutput(OutputModel):
    key: str = Field(description="A short key in lower case with underscores, such as `students`.")
    label: str = Field(
        description=f"What the user reads, at most {CHOICE_LENGTH} characters, in plain text."
    )
    description: str | None = Field(
        default=None,
        description=(
            f"What happens if the user picks it, in one sentence of at most {DESCRIPTION_LENGTH} "
            "characters, in plain text. Leave it out when the label already says it."
        ),
    )


class ReviewQuestionOutput(OutputModel):
    key: str = Field(description="A short key in lower case with underscores, unique here.")
    kind: Literal["single_select", "multi_select", "free_text"] = Field(
        description=(
            "Prefer `single_select` (one answer) or `multi_select` (several) with choices that "
            "you propose, so that the user only picks. Use `free_text` only when no set of "
            "choices could fit. The user can always answer something else."
        )
    )
    prompt: str = Field(
        description=(
            f"The question in one sentence of at most {QUESTION_LENGTH} characters, in plain text."
        )
    )
    choices: list[ReviewChoiceOutput] = Field(
        default_factory=list,
        description=f"{_CHOICES} choices for a selection; none for a `free_text`.",
    )
    default_choice_keys: list[str] = Field(
        default_factory=list,
        description=(
            "Your own assumption: the key of the choice you would take (one for `single_select`). "
            "Always give it, so that the user can accept the review without answering."
        ),
    )


class ReviewOutput(OutputModel):
    """What the user is asked at the review that follows the node: what to look at, the answers
    it suggests, and the few decisions that only the user can make."""

    prompt: str = Field(
        description=(
            f"One to three sentences to the user, at most {PROMPT_LENGTH} characters, in the "
            "output language: "
            "what to look at in this review, with what you found, for example how many conflicts "
            "are still open and what they are about. Plain words, never keys, in plain text "
            "without Markdown."
        )
    )
    options: list[ReviewOptionOutput] = Field(
        default_factory=list,
        description="Suggestions for the options of the review, only for the ones that exist.",
    )
    questions: list[ReviewQuestionOutput] = Field(
        default_factory=list,
        description=(
            f"At most {MAX_QUESTIONS} questions about decisions that only the user can make and "
            "that you "
            "cannot settle from what you read, for example which of two conflicting wishes wins. "
            "Do not ask what you can decide yourself, and never ask the same thing twice. Make "
            "each one a choice that you propose, with your own assumption as the default, so "
            "that the user answers by picking and types only when the proposal is not right. "
            "Leave the list empty when there is nothing to ask."
        ),
    )


def _review_for(checkpoint: str) -> Any:
    """The review of one checkpoint: the key of each suggestion is one of the options that the
    checkpoint has, which the schema tells the model with what each one is."""
    options = workflow_definition.nodes()[checkpoint]["options"]
    keys: Any = Literal[tuple(str(option["key"]) for option in options)]
    meaning = "; ".join(f'`{option["key"]}` is "{option["label"]}"' for option in options)
    option_model: Any = create_model(
        f"ReviewOptionOf_{checkpoint}",
        __base__=ReviewOptionOutput,
        key=(keys, Field(description=f"The option this is about: {meaning}.")),
    )
    return create_model(
        f"ReviewOf_{checkpoint}",
        __base__=ReviewOutput,
        options=(
            list[option_model],
            Field(
                default_factory=list,
                description="Suggestions for the options of the review, only for the ones you "
                "have something to say about.",
            ),
        ),
    )


PersonasReview = _review_for("checkpoint_personas")
AnalysisReview = _review_for("checkpoint_analysis")
SpecificationReview = _review_for("checkpoint_spec")


class PlannerQuestionsOutput(NarratedOutput):
    """What the planner asks the user before it writes the plan: the questions that the idea
    leaves open, or none. The questions are not a part of the plan document."""

    report: Report
    questions: list[ReviewQuestionOutput] = Field(
        default_factory=list,
        description=(
            f"At most {MAX_QUESTIONS} questions whose answers would change the plan, the "
            "research and the "
            "interviews that follow and that the idea does not settle, such as who the users "
            "are, the scale, the region, a rule that must hold or a system to connect to. Ask "
            "only what the idea leaves open; return an empty list when it already settles "
            f"these. Prefer `single_select` or `multi_select` with {_CHOICES} choices that "
            "you propose from what you understand of the idea, and always give your own "
            "assumption in `default_choice_keys`, so that the user only has to pick and may "
            "accept the proposal without typing. Use `free_text` only when no set of choices "
            "could fit. The user can always answer something else, so do not add a choice "
            "for it."
        ),
    )
