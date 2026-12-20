"""The issues of an answer, found by its schema or written as a message to the model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import ValidationError

# A broken answer can be very long and wrong in many places: the message shows enough to correct it.
GIVEN_LENGTH = 200
ISSUES_SHOWN = 20
# What Pydantic calls a field that the answer leaves out.
MISSING = "missing"


class InvalidOutputError(AppError):
    """`output_invalid`: the model gave no answer that can be used. The message names the issues."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        self.issues = tuple(issues)
        super().__init__(ErrorCode.OUTPUT_INVALID, describe_issues(self.issues))


def issues_of(error: ValidationError) -> list[ValidationIssue]:
    """What a schema found wrong with an answer."""
    return [
        ValidationIssue(
            reason=found["msg"],
            path=_path_of(found["loc"]),
            # For a field that is left out, the input is everything around it.
            given=None if found["type"] == MISSING else str(found["input"]),
        )
        for found in error.errors(include_url=False, include_context=False)
    ]


def describe_issues(issues: Sequence[ValidationIssue]) -> str:
    """The issues as a numbered list, one on each line."""
    lines = [f"{number}. {_line(issue)}" for number, issue in enumerate(issues, start=1)]
    left = len(lines) - ISSUES_SHOWN
    return "\n".join([*lines[:ISSUES_SHOWN], *([f"... and {left} more."] if left > 0 else [])])


def _line(issue: ValidationIssue) -> str:
    where = f"`{issue.path}`: " if issue.path else ""
    given = "" if issue.given is None else f" You gave: {_cut(issue.given)!r}."
    closest = "" if issue.closest is None else f" The closest one is {issue.closest!r}."
    return f"{where}{issue.reason.rstrip('.')}.{given}{closest}"


def _cut(text: str) -> str:
    return text if len(text) <= GIVEN_LENGTH else f"{text[:GIVEN_LENGTH]}..."


def _path_of(location: tuple[int | str, ...]) -> str:
    path = ""
    for part in location:
        path += f"[{part}]" if isinstance(part, int) else f".{part}"
    return path.removeprefix(".")
