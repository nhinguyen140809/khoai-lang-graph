"""Idempotency keys: a request that starts work can be repeated safely.

A repeated request with the same key gets the first response back and does the work no second time,
for as long as the settings keep a key. A key belongs to the user who sent it and to one request
(method, path and body); using it for another request, or with another body, is a
`422 idempotency_conflict`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.idempotent_requests.idempotency_keys import IdempotencyKeyRow
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.state.app_state import platform_settings_of
from khoailanggraph.shared.http.state.request_state import user_id_of
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode, idempotency_conflict, unauthenticated

if TYPE_CHECKING:
    from datetime import timedelta

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.user_id import UserId


OTHER_REQUEST = "The key was used for another request."
OTHER_BODY = "The key was used with another body."


@dataclass(frozen=True)
class KeyedRequest:
    """A request as its key is checked: the key, the method and path, the hash of the method, the
    path and the body, and how long a key is kept."""

    key: str | None
    scope: str
    request_hash: str
    lifetime: timedelta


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
    lifetime = platform_settings_of(request.app).http.idempotency_key_lifetime
    return KeyedRequest(request.headers.get("Idempotency-Key"), scope, digest, lifetime)


async def find_response(
    session: AsyncSession, user_id: UserId, request: KeyedRequest
) -> tuple[int, object] | None:
    """The status and body stored for this key, when it was used for this request within the
    lifetime of a key; None when the key is absent, unknown or expired. A key stored before the
    hash was kept is checked on its method and path only."""
    if not request.key:
        return None
    row = await session.get(IdempotencyKeyRow, (user_id, request.key))
    if row is None:
        return None
    if row.created_at < utcnow().replace(tzinfo=None) - request.lifetime:
        await session.delete(row)
        await session.flush()
        return None
    if row.scope != request.scope:
        raise idempotency_conflict(OTHER_REQUEST)
    if row.request_hash is not None and row.request_hash != request.request_hash:
        raise idempotency_conflict(OTHER_BODY)
    return row.response_status, json.loads(row.response_json.decode("utf-8"))


async def store_response(
    session: AsyncSession,
    user_id: UserId,
    request: KeyedRequest,
    status: int,
    body: object,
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
            response_json=json_bytes(body),
        )
    )
    await session.flush()


@dataclass(frozen=True)
class IdempotentRequest:
    """A request that starts work, for the signed-in user, with the key it may carry."""

    keyed: KeyedRequest
    session: AsyncSession
    user_id: UserId

    async def replay(self) -> JSONResponse | None:
        """The stored response when the request repeats one that carried the same key."""
        stored = await find_response(self.session, self.user_id, self.keyed)
        return None if stored is None else JSONResponse(status_code=stored[0], content=stored[1])

    async def remember(
        self, status: int, body: object, headers: dict[str, str] | None = None
    ) -> JSONResponse:
        """Store the response when the request carries a key, and send it."""
        await store_response(self.session, self.user_id, self.keyed, status, body)
        return JSONResponse(status_code=status, content=body, headers=headers)


@raises(ErrorCode.IDEMPOTENCY_CONFLICT)
async def idempotent_request(request: Request, db: deps.DbSession) -> IdempotentRequest:
    """The request of the signed-in user as its key is checked."""
    user_id = user_id_of(request)
    if user_id is None:
        raise unauthenticated()
    return IdempotentRequest(await keyed(request), db, user_id)


# A route whose request can be repeated safely takes `Idempotent`: it answers a repeat with
# `replay()` and keeps its answer with `remember()`, in the transaction of its work.
Idempotent = Annotated[IdempotentRequest, Depends(idempotent_request)]
