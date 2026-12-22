"""The signed-in user as a route takes it."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from khoailanggraph.features.me.models import UserRow
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.request_state import user_of
from khoailanggraph.shared.types.errors import ErrorCode, unauthenticated

SESSION_COOKIE = "khoailanggraph_session"


@raises(ErrorCode.UNAUTHENTICATED)
async def require_user(request: Request) -> UserRow:  # noqa: RUF029 - FastAPI runs a sync one in a thread
    """The signed-in user that the session middleware found; 401 without one."""
    user = user_of(request, UserRow)
    if user is None:
        raise unauthenticated()
    return user


CurrentUser = Annotated["UserRow", Depends(require_user)]

# The mark of a router or a route open only to a signed-in user: `dependencies=[SignedIn]`. A route
# that reads the user takes `CurrentUser`; the request finds the user once for both.
SignedIn = Depends(require_user)
