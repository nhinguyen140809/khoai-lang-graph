"""RFC 9457 Problem Details responses, with the stable `code` of the API design.

One shape for every error (docs/API.md §3): `type`, `title`, `status`, `code`,
`detail` and `errors` for validation field problems. Feature code raises
ApiError; this module is the single place that turns it into a response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi.responses import JSONResponse

from khoailanggraph.domain.errors import IntegrityError, NotNumberedError

if TYPE_CHECKING:
    from fastapi import Request

MEDIA_TYPE = "application/problem+json"


class ApiError(Exception):
    """Any error the API answers with; carries the stable `code` itself."""

    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str | None = None,
        errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(title if detail is None else detail)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors

    def body(self) -> dict[str, Any]:  # noqa: D102 - older than the rule
        response: dict[str, Any] = {
            "type": "about:blank",
            "title": self.title,
            "status": self.status,
            "code": self.code,
        }
        if self.detail is not None:
            response["detail"] = self.detail
        if self.errors:
            response["errors"] = self.errors
        return response


def unauthenticated() -> ApiError:
    """The one answer every protected endpoint gives without a session."""
    return ApiError(401, "unauthenticated", "Unauthenticated", "Sign in to continue.")


def problem_response(error: ApiError) -> JSONResponse:
    """Render an ApiError as a Problem Details response."""
    return JSONResponse(status_code=error.status, content=error.body(), media_type=MEDIA_TYPE)


async def integrity_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """A write that the integrity rules of the domain refuse is a `422 validation_failed`, with
    each broken rule at the field it concerns."""
    if not isinstance(exc, IntegrityError):
        raise exc
    errors = [
        {"field": violation.path or violation.rule, "message": violation.message}
        for violation in exc.violations
    ]
    return problem_response(
        ApiError(
            422,
            "validation_failed",
            "Validation failed",
            "The change breaks a rule of the document.",
            errors=errors,
        )
    )


async def not_numbered_handler(_request: Request, exc: Exception) -> JSONResponse:
    """The FastAPI exception handler that renders a record that could not be numbered."""
    if not isinstance(exc, NotNumberedError):
        raise exc
    return problem_response(
        ApiError(
            409,
            "invalid_state",
            "Invalid state",
            f"The {exc.what} could not be numbered; try again.",
        )
    )


async def api_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """The FastAPI exception handler that renders ApiError."""
    if not isinstance(exc, ApiError):
        raise exc
    return problem_response(exc)
