"""The rules an answer to an interrupt must hold before the run continues from it.

Each function returns the problems it finds as `{field, message}` entries with the path of the
field in the resume body, so that the route can answer `422 validation_failed` at that field.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any

from khoailanggraph.modules.runs.domain import messages

if TYPE_CHECKING:
    from khoailanggraph.shared.types.errors import FieldProblem


class InterruptAnswerField(StrEnum):
    """A field of an answer to an interrupt that a problem may name."""

    OPTION = "option"
    FEEDBACK = "feedback"
    ANSWERS = "answers"


def _answer_field(question_key: str) -> str:
    """The path of the answer to one question."""
    return f"{InterruptAnswerField.ANSWERS}.{question_key}"


def option_problems(
    options: list[dict[str, Any]], option: str | None, feedback: str | None
) -> list[FieldProblem]:
    """The option is one of the interrupt (or absent when it has none), and feedback is given
    when the option requires it."""
    if not options:
        return (
            []
            if option is None
            else [{"field": InterruptAnswerField.OPTION, "message": messages.REVIEW_HAS_NO_OPTIONS}]
        )
    keys = [str(entry["key"]) for entry in options]
    if option is None or option not in keys:
        return [
            {
                "field": InterruptAnswerField.OPTION,
                "message": messages.OPTION_NOT_OFFERED.format(options=", ".join(sorted(keys))),
            }
        ]
    chosen = next(entry for entry in options if entry["key"] == option)
    if chosen.get("requires_feedback") and not (feedback or "").strip():
        return [{"field": InterruptAnswerField.FEEDBACK, "message": messages.FEEDBACK_MISSING}]
    return []


def _answer_problems(question: dict[str, Any], answer: dict[str, Any]) -> list[str]:
    kind = question["type"]
    keys = list(answer.get("choice_keys") or [])
    text = (answer.get("text") or "").strip()
    number = answer.get("number")
    choices = {str(choice["key"]): choice for choice in question.get("choices", [])}
    problems: list[str] = []
    if kind in {"single_select", "multi_select"}:
        problems += [messages.NOT_A_CHOICE.format(choice=key) for key in keys if key not in choices]
        if kind == "single_select" and len(keys) != 1:  # noqa: PLR2004 - older than the rule
            problems.append(messages.NOT_ONE_CHOICE)
        low, high = question.get("min_selected"), question.get("max_selected")
        if kind == "multi_select" and low is not None and len(keys) < low:  # noqa: PLR2004 - older than the rule
            problems.append(messages.TOO_FEW_CHOICES.format(count=low))
        if kind == "multi_select" and high is not None and len(keys) > high:  # noqa: PLR2004 - older than the rule
            problems.append(messages.TOO_MANY_CHOICES.format(count=high))
        if any(choices.get(key, {}).get("requires_text") for key in keys) and not text:
            problems.append(messages.CHOICE_TEXT_MISSING)
    elif kind == "free_text" and not text:  # noqa: PLR2004 - older than the rule
        problems.append(messages.TEXT_MISSING)
    elif kind == "number" and number is None:  # noqa: PLR2004 - older than the rule
        problems.append(messages.NUMBER_MISSING)
    return problems


def answer_problems(questions: list[dict[str, Any]], answers: dict[str, Any]) -> list[FieldProblem]:
    """Every question that is required is answered, an answer that is given follows the rules of
    its question, and no answer is for a question the review does not ask."""
    by_key = {str(question["key"]): question for question in questions}
    problems: list[FieldProblem] = [
        {"field": _answer_field(key), "message": messages.QUESTION_NOT_ASKED}
        for key in answers
        if key not in by_key
    ]
    for key, question in by_key.items():
        field = _answer_field(key)
        answer: dict[str, Any] = answers.get(key) or {}
        empty = not (
            answer.get("choice_keys")
            or (answer.get("text") or "").strip()
            or answer.get("number") is not None
        )
        if empty:
            if question.get("required"):
                problems.append({"field": field, "message": messages.ANSWER_MISSING})
            continue
        problems += [
            {"field": field, "message": message} for message in _answer_problems(question, answer)
        ]
    return problems
