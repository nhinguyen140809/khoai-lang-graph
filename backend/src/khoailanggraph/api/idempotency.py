"""Idempotency keys: a request that starts work can be repeated safely.

A repeated request with the same key within 24 hours gets the first response back and does the
work no second time. A key belongs to the user who sent it and to one request (method, path and
body); using it for another request, or with another body, is a `422 validation_failed`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from fastapi.responses import JSONResponse

from khoailanggraph.api.errors import ApiError
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.idempotency import IdempotencyKeyRow

if TYPE_CHECKING:
    import uuid

    from fastapi import Request
    from sqlalchemy.ext.asyncio import AsyncSession

KEY_LIFETIME = timedelta(hours=24)
OTHER_REQUEST = "The key was used for another request."
OTHER_BODY = "The key was used with another body."


@dataclass(frozen=True)
class KeyedRequest:
    """A request as its key is checked: the key, the method and path, and the hash of the method,
    the path and the body."""

    key: str | None
    scope: str
    request_hash: str


async def keyed(request: Request) -> KeyedRequest:
    """The key of a request and what it is checked against. A JSON body is hashed in a canonical
    form, so the same body sent with other spacing or key order is the same request."""
    scope = f"{request.method} {request.url.path}"
    raw = await request.body()
    try:
        body = json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":")).encode("utf-8")
    except ValueError:
        body = raw
    digest = hashlib.sha256(scope.encode("utf-8") + b"\n" + body).hexdigest()
    return KeyedRequest(request.headers.get("Idempotency-Key"), scope, digest)


def _reused(message: str) -> ApiError:
    return ApiError(
        422,
        "validation_failed",
        "Validation failed",
        message,
        errors=[{"field": "Idempotency-Key", "message": "Use a new key for this request."}],
    )


async def find_response(
    session: AsyncSession, user_id: uuid.UUID, request: KeyedRequest
) -> tuple[int, Any] | None:
    """The status and body stored for this key, when it was used for this request in the last 24
    hours; None when the key is absent, unknown or expired. A key stored before the hash was kept
    is checked on its method and path only."""
    if not request.key:
        return None
    row = await session.get(IdempotencyKeyRow, (user_id, request.key))
    if row is None:
        return None
    if row.created_at < utcnow().replace(tzinfo=None) - KEY_LIFETIME:
        await session.delete(row)
        await session.flush()
        return None
    if row.scope != request.scope:
        raise _reused(OTHER_REQUEST)
    if row.request_hash is not None and row.request_hash != request.request_hash:
        raise _reused(OTHER_BODY)
    return row.response_status, json.loads(row.response_json.decode("utf-8"))


async def store_response(
    session: AsyncSession,
    user_id: uuid.UUID,
    request: KeyedRequest,
    status: int,
    body: Any,  # noqa: ANN401 - older than the rule
) -> None:
    """Remember the response of a request that carried a key."""
    if not request.key:
        return
    session.add(
        IdempotencyKeyRow(
            user_id=user_id,
            key=request.key,
            scope=request.scope,
            request_hash=request.request_hash,
            response_status=status,
            response_json=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        )
    )
    await session.flush()


async def replay(
    request: Request, session: AsyncSession, user_id: uuid.UUID
) -> JSONResponse | None:
    """The stored response when the request repeats one that carried the same key."""
    stored = await find_response(session, user_id, await keyed(request))
    return None if stored is None else JSONResponse(status_code=stored[0], content=stored[1])


async def remember(  # noqa: PLR0913, PLR0917
    request: Request,
    session: AsyncSession,
    user_id: uuid.UUID,
    status: int,
    body: Any,  # noqa: ANN401 - older than the rule
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Store the response of a request that carries a key and send it."""
    await store_response(session, user_id, await keyed(request), status, body)
    return JSONResponse(status_code=status, content=body, headers=headers)
