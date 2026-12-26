"""The rate limit of all the requests of a signed-in user. It is a guard of the group of routes for
a signed-in user, so the schema lists its 429 on each of them. A route counts its own limits too,
such as the attempts to sign in, which the accounts count.
"""

from __future__ import annotations

from fastapi import Depends, Request

from khoailanggraph.shared.http import rate_limit
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode


@raises(ErrorCode.RATE_LIMITED)
async def count_request_of_user(request: Request, user: CurrentUser) -> None:
    """Refuse a user who sent too many requests lately, or let the request go on."""
    await rate_limit.count_request(request, user.id)


# The mark of the group of routes for a signed-in user: `dependencies=[RequestOfUserLimit]`.
RequestOfUserLimit = Depends(count_request_of_user)
