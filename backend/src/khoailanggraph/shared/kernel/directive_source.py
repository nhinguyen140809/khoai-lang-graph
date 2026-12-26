"""Where the instruction of a directive came from: the workflow issues a directive, and the runs
keep and show it."""

from enum import StrEnum


class DirectiveSource(StrEnum):
    """Where the instruction of a directive came from."""

    MESSAGE = "message"
    REVIEW_FEEDBACK = "review_feedback"
    REWORK = "rework"
    VALIDATION = "validation"
