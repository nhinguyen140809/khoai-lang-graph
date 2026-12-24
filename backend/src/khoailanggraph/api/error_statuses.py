"""The HTTP status of each error code that a request can fail with."""

from __future__ import annotations

from http import HTTPStatus
from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Mapping

HTTP_STATUSES: Mapping[ErrorCode, HTTPStatus] = MappingProxyType(
    {
        ErrorCode.INVALID_REQUEST: HTTPStatus.BAD_REQUEST,
        ErrorCode.UNAUTHENTICATED: HTTPStatus.UNAUTHORIZED,
        ErrorCode.FORBIDDEN: HTTPStatus.FORBIDDEN,
        ErrorCode.NOT_FOUND: HTTPStatus.NOT_FOUND,
        ErrorCode.CONFLICT: HTTPStatus.CONFLICT,
        ErrorCode.RUN_ALREADY_ACTIVE: HTTPStatus.CONFLICT,
        ErrorCode.VERSION_CONFLICT: HTTPStatus.CONFLICT,
        ErrorCode.INVALID_STATE: HTTPStatus.CONFLICT,
        ErrorCode.IDEMPOTENCY_CONFLICT: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.VALIDATION_FAILED: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.UNSUPPORTED_FORMAT: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.TOO_LARGE: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.RATE_LIMITED: HTTPStatus.TOO_MANY_REQUESTS,
        ErrorCode.BUDGET_EXCEEDED: HTTPStatus.TOO_MANY_REQUESTS,
        ErrorCode.PROVIDER_ERROR: HTTPStatus.BAD_GATEWAY,
        ErrorCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
    }
)
