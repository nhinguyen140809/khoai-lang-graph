"""What went wrong in a call to a model, as an error with a code.

A caller, and the error of a run, can so tell an answer that cannot be used from a refusal, an input
that is too long and a provider that fails.
"""

from __future__ import annotations

from enum import Enum, auto

from khoailanggraph.shared.agents.validation_issues import InvalidOutputError
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.validation_issue import ValidationIssue

CUT = ValidationIssue(
    "The answer was cut because it was too long. Write it shorter and do not repeat yourself"
)
REFUSED = "The model refused to answer."


class EarlyFinish(Enum):
    """Why an answer ended before the model was done with it."""

    REFUSAL = auto()
    LENGTH = auto()


class ProviderCallError(AppError):
    """`provider_error`, or a more exact code: the provider gave no answer. `may_pass` says that the
    same call may succeed when it is made again."""

    def __init__(self, code: ErrorCode, detail: str, *, may_pass: bool) -> None:
        super().__init__(code, detail)
        self.may_pass = may_pass


type CallFailure = InvalidOutputError | ProviderCallError


def early_finish_failure(finish: EarlyFinish) -> CallFailure:
    """The failure of an answer that ended early. The model can write a shorter answer, but it
    refuses the same question again."""
    if finish is EarlyFinish.LENGTH:
        return InvalidOutputError([CUT])
    return ProviderCallError(ErrorCode.REFUSED, REFUSED, may_pass=False)


def is_worth_another(failure: CallFailure) -> bool:
    """Whether another attempt may succeed: the model can correct its answer, and a failure of the
    provider may pass."""
    return isinstance(failure, InvalidOutputError) or failure.may_pass
