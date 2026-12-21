"""The signed-in user as a route takes it."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from khoailanggraph.features.me.models import UserRow
from khoailanggraph.platform.http.request_state import user_of
from khoailanggraph.shared.types.errors import unauthenticated

SESSION_COOKIE = "khoailanggraph_session"


async def require_user(request: Request) -> UserRow:  # noqa: RUF029 - FastAPI runs a sync one in a thread
    """The signed-in user that the session middleware found; 401 without one."""
    user = user_of(request, UserRow)
    if user is None:
        raise unauthenticated()
    return user


CurrentUser = Annotated["UserRow", Depends(require_user)]
