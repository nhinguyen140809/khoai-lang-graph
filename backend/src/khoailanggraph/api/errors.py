"""RFC 9457 Problem Details responses, with the stable `code` of the API design.

One shape for every error: `type`, `title`, `status`, `code`, `detail` and `errors` for field
problems. Code anywhere raises an `AppError` that names its code; this module is the one place that
turns an error into a response, with the status that `HTTP_STATUSES` gives the code and the title
and the type that the registry gives it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NewType

import structlog
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from khoailanggraph.api.error_statuses import HTTP_STATUSES
from khoailanggraph.api.request_context import REQUEST_ID_HEADER
from khoailanggraph.shared.http.state.app_state import platform_settings_of
from khoailanggraph.shared.http.state.request_state import request_id_of
from khoailanggraph.shared.types.errors import (
    ERRORS,
    AppError,
    ErrorCode,
    FieldProblem,
    RateLimitedError,
    validation_failed,
)
from khoailanggraph.shared.types.media_types import MediaType

if TYPE_CHECKING:
    from fastapi import Request

# The `type` of a problem that has no page of its own: its code tells it apart (RFC 9457).
BLANK_PROBLEM_TYPE = "about:blank"

logger = structlog.get_logger(__name__)

# The URI of the type of a problem: a page of its own, or `about:blank`.
ProblemType = NewType("ProblemType", str)


class Problem(BaseModel):
    """The body of every error, as the schema of the API describes it."""

    type: ProblemType
    title: str
    status: int
    code: ErrorCode
    detail: str | None = None
    errors: list[FieldProblem] | None = None


def problem_type(code: ErrorCode, base_url: str | None) -> str:
    """The URI of the type of an error: the base followed by the code, or `about:blank`."""
    return f"{base_url}{code}" if base_url else BLANK_PROBLEM_TYPE


def problem_body(error: AppError, base_url: str | None = None) -> dict[str, object]:
    """The Problem Details of an error."""
    spec = ERRORS[error.code]
    body: dict[str, object] = {
        "type": problem_type(error.code, base_url),
        "title": spec.title,
        "status": HTTP_STATUSES.get(error.code),
        "code": str(error.code),
    }
    if error.detail is not None:
        body["detail"] = error.detail
    if error.errors:
        body["errors"] = error.errors
    return body


def _headers(error: AppError) -> dict[str, str]:
    """What the response to an error says outside its body."""
    return {"Retry-After": str(error.retry_after)} if isinstance(error, RateLimitedError) else {}


def problem_response(error: AppError, request: Request) -> JSONResponse:
    """Render an error as a Problem Details response."""
    http = platform_settings_of(request.app).http
    base_url = http.problem_type_base_url
    status = HTTP_STATUSES.get(error.code)
    if status is None:
        msg = f"{error.code} is not an error of the HTTP layer"
        raise ValueError(msg)
    return JSONResponse(
        status_code=status,
        content=problem_body(error, base_url),
        media_type=MediaType.PROBLEM_JSON,
        headers=_headers(error),
    )


async def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Any error that carries a code, the errors of the domain among them."""
    if not isinstance(exc, AppError):
        raise exc
    if exc.code not in HTTP_STATUSES:
        # The code belongs to a run, so it means nothing to the sender of a request.
        return await unhandled_error_handler(request, exc)
    return problem_response(exc, request)


async def request_validation_handler(request: Request, exc: Exception) -> JSONResponse:  # noqa: RUF029 - Starlette runs a sync handler in a thread
    """A request that fails the schema of its body or parameters: `422 validation_failed`, with
    each problem at its field."""
    if not isinstance(exc, RequestValidationError):
        raise exc
    problems = [
        FieldProblem(
            field=".".join(str(part) for part in item.get("loc", [])[1:]),
            message=item.get("msg", "Enter a value."),
        )
        for item in exc.errors()
    ]
    return problem_response(validation_failed(errors=problems), request)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:  # noqa: RUF029 - Starlette runs a sync handler in a thread
    """Anything else: `500 internal_error`, with no detail; the error goes to the log."""
    # This handler runs outside the middleware that binds the id of the request to the log and
    # writes it to the response, so it does both itself.
    request_id = request_id_of(request)
    logger.error(
        "unhandled error",
        path=request.url.path,
        request_id=request_id,
        exc_info=exc,
    )
    response = problem_response(AppError(ErrorCode.INTERNAL_ERROR), request)
    if request_id is not None:
        response.headers[REQUEST_ID_HEADER] = request_id
    return response
