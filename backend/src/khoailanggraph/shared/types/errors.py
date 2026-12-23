"""The error codes of the application, what each one means, and the error that carries one.

Every code is defined here once. A place that fails names the code and what is particular to this
failure (`detail`, field problems); the status, the title and the problem type come from the
registry. Turning an error into an HTTP answer or into the error of a run happens in one place of
each layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


class Layer(StrEnum):
    """Where a code can appear."""

    HTTP = "http"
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
    """What a code means: where it appears, its HTTP status there, and its short summary."""

    layers: frozenset[Layer]
    http_status: int | None
    title: str


_HTTP = frozenset({Layer.HTTP})
_RUN = frozenset({Layer.RUN, Layer.STEP})

ERRORS: Mapping[ErrorCode, ErrorSpec] = MappingProxyType(
    {
        ErrorCode.INVALID_REQUEST: ErrorSpec(_HTTP, 400, "Invalid request"),
        ErrorCode.UNAUTHENTICATED: ErrorSpec(_HTTP, 401, "Unauthenticated"),
        ErrorCode.FORBIDDEN: ErrorSpec(_HTTP, 403, "Forbidden"),
        ErrorCode.NOT_FOUND: ErrorSpec(_HTTP, 404, "Not found"),
        ErrorCode.CONFLICT: ErrorSpec(_HTTP, 409, "Conflict"),
        ErrorCode.RUN_ALREADY_ACTIVE: ErrorSpec(_HTTP, 409, "Run already active"),
        ErrorCode.VERSION_CONFLICT: ErrorSpec(_HTTP, 409, "Version conflict"),
        ErrorCode.INVALID_STATE: ErrorSpec(_HTTP, 409, "Invalid state"),
        ErrorCode.IDEMPOTENCY_CONFLICT: ErrorSpec(_HTTP, 422, "Idempotency conflict"),
        ErrorCode.VALIDATION_FAILED: ErrorSpec(_HTTP, 422, "Validation failed"),
        ErrorCode.UNSUPPORTED_FORMAT: ErrorSpec(_HTTP, 422, "Unsupported format"),
        ErrorCode.TOO_LARGE: ErrorSpec(_HTTP, 422, "Too large"),
        ErrorCode.RATE_LIMITED: ErrorSpec(_HTTP, 429, "Rate limited"),
        ErrorCode.BUDGET_EXCEEDED: ErrorSpec(_HTTP | _RUN, 429, "Budget exceeded"),
        ErrorCode.PROVIDER_ERROR: ErrorSpec(_HTTP | _RUN, 502, "Provider error"),
        ErrorCode.OUTPUT_INVALID: ErrorSpec(_RUN, None, "Output invalid"),
        ErrorCode.REFUSED: ErrorSpec(_RUN, None, "Refused"),
        ErrorCode.CONTEXT_OVERFLOW: ErrorSpec(_RUN, None, "Context overflow"),
        ErrorCode.INTERNAL_ERROR: ErrorSpec(_HTTP, 500, "Internal error"),
        ErrorCode.NODE_FAILED: ErrorSpec(_RUN, None, "Node failed"),
        ErrorCode.STEP_LIMIT_EXCEEDED: ErrorSpec(_RUN, None, "Step limit exceeded"),
        ErrorCode.COST_LIMIT_EXCEEDED: ErrorSpec(_RUN, None, "Cost limit exceeded"),
        ErrorCode.TIMEOUT: ErrorSpec(_RUN, None, "Timeout"),
        ErrorCode.SERVER_RESTARTED: ErrorSpec(_RUN, None, "Server restarted"),
        ErrorCode.ITEM_CONFLICT: ErrorSpec(_RUN, None, "Item conflict"),
        ErrorCode.ASSISTANT_FAILED: ErrorSpec(_RUN, None, "Assistant failed"),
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
