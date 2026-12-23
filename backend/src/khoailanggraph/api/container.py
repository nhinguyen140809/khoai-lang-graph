"""What the API process builds once and shares between its requests and the runs it walks.

Only the entry point reads this container. The routes read a value through its key in
`platform.app_state`, which `keep_container` gives the providers here; a class takes what it needs
through its constructor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from dependency_injector import providers

from khoailanggraph.api.workflow_rules import LatestAgentRoles, latest_run_defaults_rules
from khoailanggraph.features import artifacts, model_catalog, runs
from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    AGENT_ROLES,
    RUN_DEFAULTS_RULES,
)
from khoailanggraph.modules.accounts.infrastructure.session_reader import AccountSessionReader
from khoailanggraph.modules.projects.infrastructure.dependencies import (
    ITEM_COUNTS,
    PROJECT_AGENT_ROLES,
    PROJECT_RUN_DEFAULTS_RULES,
    RUN_OVERVIEW,
    UNFINISHED_RUNS,
)
from khoailanggraph.platform.app_state import (
    SESSION_FACTORY,
    SETTINGS,
    SYNC_ENGINE,
    AppKey,
    AppState,
    keep_state,
    state_of,
)
from khoailanggraph.platform.db import make_async_engine, make_session_factory
from khoailanggraph.platform.http.rate_limit import RATE_LIMITER, make_limiter
from khoailanggraph.platform.http.session_reading import SESSION_READER
from khoailanggraph.process_container import ProcessContainer

if TYPE_CHECKING:
    import asyncio

    from fastapi import FastAPI


class AppContainer(ProcessContainer):
    """What the API process builds from its settings.

    The async engine is a `Singleton` that the lifespan disposes: an async `Resource` would turn
    every provider that depends on it into one that returns an awaitable.
    """

    async_engine = providers.Singleton(
        make_async_engine, ProcessContainer.settings.provided.database
    )
    session_factory = providers.Singleton(make_session_factory, async_engine)
    rate_limiter = providers.Singleton(
        make_limiter, ProcessContainer.settings.provided.rate_limits, session_factory
    )
    session_reader = providers.Singleton(
        AccountSessionReader,
        open_session=session_factory,
        touch_interval=ProcessContainer.settings.provided.auth.session_last_seen_interval,
    )
    agent_roles = providers.Singleton(LatestAgentRoles, ProcessContainer.model_registry)
    run_defaults_rules = providers.Singleton(latest_run_defaults_rules)
    executor = providers.Singleton(
        runs.run_executor, ProcessContainer.settings.provided.runs.run_execution
    )
    # The replies being written; the event loop keeps no task alive by itself.
    reply_tasks: providers.Singleton[set[asyncio.Task[None]]] = providers.Singleton(set)
    run_dispatcher = providers.Singleton(
        runs.run_dispatcher,
        run_job_dependencies=ProcessContainer.run_job_dependencies,
        reply_job_dependencies=ProcessContainer.reply_job_dependencies,
        engine=ProcessContainer.sync_engine,
        open_session=session_factory,
        executor=executor,
        reply_tasks=reply_tasks,
    )


# The container itself, for the entry point and the tests that build the app.
CONTAINER: AppKey[AppContainer] = AppKey("container")


def keep_container(app: FastAPI, container: AppContainer) -> None:
    """Provide each value that the app reads under its key, from the providers of the container."""
    state = AppState()
    CONTAINER.provide(state, lambda: container)
    SETTINGS.provide(state, container.settings)
    SESSION_FACTORY.provide(state, container.session_factory)
    SYNC_ENGINE.provide(state, container.sync_engine)
    RATE_LIMITER.provide(state, container.rate_limiter)
    SESSION_READER.provide(state, container.session_reader)
    AGENT_ROLES.provide(state, container.agent_roles)
    RUN_DEFAULTS_RULES.provide(state, container.run_defaults_rules)
    PROJECT_AGENT_ROLES.provide(state, container.agent_roles)
    PROJECT_RUN_DEFAULTS_RULES.provide(state, container.run_defaults_rules)
    RUN_OVERVIEW.provide(state, lambda: runs.run_overview)
    UNFINISHED_RUNS.provide(state, lambda: runs.unfinished_runs)
    ITEM_COUNTS.provide(state, lambda: artifacts.SqlItemCounts)
    model_catalog.MODEL_REGISTRY.provide(state, container.model_registry)
    runs.RUN_DISPATCHER.provide(state, container.run_dispatcher)
    keep_state(app, state)


def container_of(app: FastAPI) -> AppContainer:
    """The container of the app."""
    return state_of(app, CONTAINER)
