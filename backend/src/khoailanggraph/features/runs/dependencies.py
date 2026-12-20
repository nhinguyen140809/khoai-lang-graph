"""What the run routes take from their request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from khoailanggraph.api import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.runs.config import RunPolicy


def run_policy(
    db: deps.DbSession, user: deps.CurrentUser, settings: deps.CurrentSettings
) -> RunPolicy:
    """The policy for the signed-in user, by the run settings."""
    return RunPolicy(db, user, settings.runs)


Policy = Annotated[RunPolicy, Depends(run_policy)]
