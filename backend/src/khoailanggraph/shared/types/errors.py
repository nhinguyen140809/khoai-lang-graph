"""The error codes of the application, what each one means, and the error that carries one.

Every code is defined here once. A place that fails names the code and what is particular to this
failure (`detail`, field problems); the title comes from the registry. The layer that answers
requests and the runs each turn an error into their own answer, in one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


class Layer(StrEnum):
    """Where in a run a code can appear; a code that only a request fails with appears in none.
    Which codes a request answers with is for the layer that answers requests to say."""

    RUN = "run"
    STEP = "step"


class ErrorCode(StrEnum):
    """The stable value a client branches on."""

    INVALID_REQUEST = "invalid_request"
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    RUN_ALREADY_ACTIVE = "run_already_active"
    VERSION_CONFLICT = "version_conflict"
    INVALID_STATE = "invalid_state"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    VALIDATION_FAILED = "validation_failed"
    UNSUPPORTED_FORMAT = "unsupported_format"
    TOO_LARGE = "too_large"
    RATE_LIMITED = "rate_limited"
    BUDGET_EXCEEDED = "budget_exceeded"
    PROVIDER_ERROR = "provider_error"
    OUTPUT_INVALID = "output_invalid"
    REFUSED = "refused"
    CONTEXT_OVERFLOW = "context_overflow"
    INTERNAL_ERROR = "internal_error"
    NODE_FAILED = "node_failed"
    STEP_LIMIT_EXCEEDED = "step_limit_exceeded"
    COST_LIMIT_EXCEEDED = "cost_limit_exceeded"
    TIMEOUT = "timeout"
    SERVER_RESTARTED = "server_restarted"
    ITEM_CONFLICT = "item_conflict"
    ASSISTANT_FAILED = "assistant_failed"


@dataclass(frozen=True)
class ErrorSpec:
    """What a code means: where in a run it appears and its short summary."""

    layers: frozenset[Layer]
    title: str


_REQUEST_ONLY: frozenset[Layer] = frozenset()
_RUN = frozenset({Layer.RUN, Layer.STEP})

ERRORS: Mapping[ErrorCode, ErrorSpec] = MappingProxyType(
    {
        ErrorCode.INVALID_REQUEST: ErrorSpec(_REQUEST_ONLY, "Invalid request"),
        ErrorCode.UNAUTHENTICATED: ErrorSpec(_REQUEST_ONLY, "Unauthenticated"),
        ErrorCode.FORBIDDEN: ErrorSpec(_REQUEST_ONLY, "Forbidden"),
        ErrorCode.NOT_FOUND: ErrorSpec(_REQUEST_ONLY, "Not found"),
        ErrorCode.CONFLICT: ErrorSpec(_REQUEST_ONLY, "Conflict"),
        ErrorCode.RUN_ALREADY_ACTIVE: ErrorSpec(_REQUEST_ONLY, "Run already active"),
        ErrorCode.VERSION_CONFLICT: ErrorSpec(_REQUEST_ONLY, "Version conflict"),
        ErrorCode.INVALID_STATE: ErrorSpec(_REQUEST_ONLY, "Invalid state"),
        ErrorCode.IDEMPOTENCY_CONFLICT: ErrorSpec(_REQUEST_ONLY, "Idempotency conflict"),
        ErrorCode.VALIDATION_FAILED: ErrorSpec(_REQUEST_ONLY, "Validation failed"),
        ErrorCode.UNSUPPORTED_FORMAT: ErrorSpec(_REQUEST_ONLY, "Unsupported format"),
        ErrorCode.TOO_LARGE: ErrorSpec(_REQUEST_ONLY, "Too large"),
        ErrorCode.RATE_LIMITED: ErrorSpec(_REQUEST_ONLY, "Rate limited"),
        ErrorCode.BUDGET_EXCEEDED: ErrorSpec(_RUN, "Budget exceeded"),
        ErrorCode.PROVIDER_ERROR: ErrorSpec(_RUN, "Provider error"),
        ErrorCode.OUTPUT_INVALID: ErrorSpec(_RUN, "Output invalid"),
        ErrorCode.REFUSED: ErrorSpec(_RUN, "Refused"),
        ErrorCode.CONTEXT_OVERFLOW: ErrorSpec(_RUN, "Context overflow"),
        ErrorCode.INTERNAL_ERROR: ErrorSpec(_REQUEST_ONLY, "Internal error"),
        ErrorCode.NODE_FAILED: ErrorSpec(_RUN, "Node failed"),
        ErrorCode.STEP_LIMIT_EXCEEDED: ErrorSpec(_RUN, "Step limit exceeded"),
        ErrorCode.COST_LIMIT_EXCEEDED: ErrorSpec(_RUN, "Cost limit exceeded"),
        ErrorCode.TIMEOUT: ErrorSpec(_RUN, "Timeout"),
        ErrorCode.SERVER_RESTARTED: ErrorSpec(_RUN, "Server restarted"),
        ErrorCode.ITEM_CONFLICT: ErrorSpec(_RUN, "Item conflict"),
        ErrorCode.ASSISTANT_FAILED: ErrorSpec(_RUN, "Assistant failed"),
    }
)


class FieldProblem(TypedDict):
    """One field of a request that fails a rule, and what is wrong with it."""

    field: str
    message: str


class AppError(Exception):
    """An error that carries its code; what is particular to this failure is `detail` and the
    field problems."""

    def __init__(
        self,
        code: ErrorCode,
        detail: str | None = None,
        errors: Sequence[FieldProblem] = (),
    ) -> None:
        super().__init__(detail or ERRORS[code].title)
        self.code = code
        self.detail = detail
        self.errors = list(errors)

    @property
    def spec(self) -> ErrorSpec:
        """What the code of this error means."""
        return ERRORS[self.code]


def run_code_of(error: Exception) -> ErrorCode:
    """The code a run or a step fails with because of `error`: its own when a run can fail with it,
    else `node_failed`."""
    if isinstance(error, AppError) and Layer.RUN in error.spec.layers:
        return error.code
    return ErrorCode.NODE_FAILED


def run_code_named(value: object) -> ErrorCode:
    """The code that a failed step stored; a value that is not a known code is `node_failed`."""
    try:
        return ErrorCode(str(value))
    except ValueError:
        return ErrorCode.NODE_FAILED


class RateLimitedError(AppError):
    """`rate_limited`, with the whole seconds after which the request may be sent again."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(ErrorCode.RATE_LIMITED, TRY_AGAIN_SOON)
        self.retry_after = retry_after


# The words of the errors that are raised without being told them.
TRY_AGAIN_SOON = "Too many requests; try again soon."
FIELDS_INVALID = "The request has fields that are not valid."
SIGN_IN = "Sign in to continue."
NEW_IDEMPOTENCY_KEY = "Use a new key for this request."
IDEMPOTENCY_KEY_FIELD = "Idempotency-Key"


# One function for each code that is raised in more than one place.


def not_found(detail: str) -> AppError:
    """`not_found`: the resource does not exist, or belongs to someone else."""
    return AppError(ErrorCode.NOT_FOUND, detail)


def validation_failed(detail: str | None = None, errors: Sequence[FieldProblem] = ()) -> AppError:
    """`validation_failed`: the request breaks a rule; `errors` says which field and why."""
    return AppError(ErrorCode.VALIDATION_FAILED, detail, errors)


def fields_invalid(problems: Sequence[FieldProblem]) -> AppError:
    """`validation_failed` for fields of the request, each with its problem."""
    return validation_failed(FIELDS_INVALID, problems)


def field_invalid(*, field: str, message: str) -> AppError:
    """`validation_failed` for one field of the request."""
    return fields_invalid([FieldProblem(field=field, message=message)])


def invalid_state(detail: str) -> AppError:
    """`invalid_state`: the action does not apply to the current status."""
    return AppError(ErrorCode.INVALID_STATE, detail)


def invalid_request(detail: str) -> AppError:
    """`invalid_request`: a malformed request or an unknown parameter value."""
    return AppError(ErrorCode.INVALID_REQUEST, detail)


def version_conflict(detail: str) -> AppError:
    """`version_conflict`: the change was based on an old version."""
    return AppError(ErrorCode.VERSION_CONFLICT, detail)


def forbidden(detail: str) -> AppError:
    """`forbidden`: the request is not allowed."""
    return AppError(ErrorCode.FORBIDDEN, detail)


def unauthenticated(detail: str = SIGN_IN) -> AppError:
    """`unauthenticated`: no valid session."""
    return AppError(ErrorCode.UNAUTHENTICATED, detail)


def run_already_active(detail: str) -> AppError:
    """`run_already_active`: the project has an unfinished run."""
    return AppError(ErrorCode.RUN_ALREADY_ACTIVE, detail)


def idempotency_conflict(detail: str) -> AppError:
    """`idempotency_conflict`: the key was used for another request; the field to change is the
    key."""
    return AppError(
        ErrorCode.IDEMPOTENCY_CONFLICT,
        detail,
        [FieldProblem(field=IDEMPOTENCY_KEY_FIELD, message=NEW_IDEMPOTENCY_KEY)],
    )


class NotNumberedError(AppError):
    """A record that takes the next number of its thread, such as a message or a run, could not get
    one: other requests kept taking the number it asked for."""

    def __init__(self, what: str) -> None:
        self.what = what
        super().__init__(ErrorCode.INVALID_STATE, f"The {what} could not be numbered; try again.")
