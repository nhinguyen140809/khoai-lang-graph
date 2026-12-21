"""Domain exceptions of the content model and the integrity rules.

The domain layer raises these; each carries its error code, and one place in the API layer turns
any error with a code into a response.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import AppError, ErrorCode, FieldProblem

if TYPE_CHECKING:
    from collections.abc import Sequence


class DomainError(AppError):
    """Base class of every error the domain layer raises."""


class NotNumberedError(DomainError):
    """A record that takes the next number of its thread, such as a message or a run, could not get
    one: other requests kept taking the number it asked for."""

    def __init__(self, what: str) -> None:
        self.what = what
        super().__init__(ErrorCode.INVALID_STATE, f"The {what} could not be numbered; try again.")


class RuleName(StrEnum):
    """The integrity rules a write can break; a violation names the rule it broke."""

    CONTENT = "content"
    ASSUMPTION_PLAN = "assumption plan"
    PLAN_VALUES = "plan values"
    ITEM_IN_ARTIFACT = "item in artifact"
    PARENT_ITEM = "parent item"
    TREE = "tree"
    SUBJECT_ITEM = "subject item"
    CURRENT_ITEM = "current item"
    KEEPS_WORDS = "keeps words"
    HOLDS_ITEMS = "holds items"
    LINK_ENDPOINTS = "link endpoints"
    NO_SELF_LINK = "no self link"
    LINK_TYPE = "link type"
    QUOTE = "quote"
    NO_CYCLE = "no cycle"
    ONE_ARTIFACT = "one artifact"
    TITLE = "title"
    REVIEW_STATUS = "review status"
    REORDER = "reorder"


class Violation:
    """One failed check: where it happened, in words a developer reads."""

    __slots__ = ("message", "path", "rule")

    def __init__(self, rule: RuleName, message: str, path: str = "") -> None:
        self.rule = rule
        self.message = message
        self.path = path

    def __str__(self) -> str:
        location = f" at {self.path}" if self.path else ""
        return f"{self.rule}{location}: {self.message}"


class StaleItemError(DomainError):
    """The item changed since it was read, because somebody else wrote it."""

    def __init__(self, item_key: str, version: int, expected_version: int) -> None:
        super().__init__(
            ErrorCode.ITEM_CONFLICT, f"{item_key} is at version {version}, not {expected_version}"
        )


class IntegrityError(DomainError):
    """One or more integrity rules rejected a write.

    The violations are pure data, so callers (a unit test, the artifact
    feature, a failing agent step) can report each one where it belongs.
    """

    def __init__(self, violations: Sequence[Violation]) -> None:
        self.violations = list(violations)
        super().__init__(
            ErrorCode.VALIDATION_FAILED,
            "The change breaks a rule of the document.",
            [
                FieldProblem(field=violation.path or violation.rule, message=violation.message)
                for violation in self.violations
            ],
        )

    def __str__(self) -> str:
        return "; ".join(str(violation) for violation in self.violations)
