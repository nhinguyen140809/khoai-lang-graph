"""The signed-in user as a route takes it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.shared.types.errors import unauthenticated

if TYPE_CHECKING:
    from khoailanggraph.features.me.models import UserRow

SESSION_COOKIE = "khoailanggraph_session"


async def require_user(request: Request) -> UserRow:  # noqa: RUF029 - FastAPI runs a sync one in a thread
    """The signed-in user that the session middleware found; 401 without one."""
    user: UserRow | None = getattr(request.state, "user", None)
    if user is None:
        raise unauthenticated()
    return user


CurrentUser = Annotated["UserRow", Depends(require_user)]
