"""What the run routes take from their request."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends

from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.runs.background import RunDispatcher
from khoailanggraph.features.runs.config import RunPolicy
from khoailanggraph.features.runs.executor import RunExecutor
from khoailanggraph.platform.app_state import (
    part_of,
    session_factory_of,
    settings_of,
    sync_engine_of,
)
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time

if TYPE_CHECKING:
    from fastapi import FastAPI


def run_policy(
    db: deps.DbSession, user: me.CurrentUser, settings: deps.CurrentSettings
) -> RunPolicy:
    """The policy for the signed-in user, by the run settings."""
    return RunPolicy(db, user, settings.runs)


Policy = Annotated[RunPolicy, Depends(run_policy)]


def run_dispatcher(app: FastAPI) -> RunDispatcher:
    """What starts the runs and the answers, with the parts that the app opened."""
    return RunDispatcher(
        settings_of(app),
        sync_engine_of(app),
        session_factory_of(app),
        part_of(app, "executor", RunExecutor),
        part_of(app, "answers", set),
    )
