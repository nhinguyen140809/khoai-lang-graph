"""The limit on how often a user starts work of a model."""

from __future__ import annotations

from fastapi import Depends, Request

from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http import rate_limits


async def count_run_request(request: Request, user: me.CurrentUser) -> None:
    """Refuse a user who started work of a model, or let it go on, too often lately."""
    await rate_limits.count_run_request(request, user.id)


# For the routes that start work of a model or let it go on.
RunRequestLimit = Depends(count_run_request)
