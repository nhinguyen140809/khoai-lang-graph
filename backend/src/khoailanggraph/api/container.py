"""What the API process builds once and shares between its requests and the runs it walks.

Only the entry point reads this container, and the dependencies of the routes through
`platform.app_state`; a class takes what it needs through its constructor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from dependency_injector import containers, providers

from khoailanggraph.features import runs
from khoailanggraph.llm import load_registry
from khoailanggraph.platform.db import (
    make_async_engine,
    make_session_factory,
    open_sync_engine,
)
from khoailanggraph.platform.http.rate_limit import make_limiter
from khoailanggraph.settings import Settings

if TYPE_CHECKING:
    import asyncio


class AppContainer(containers.DeclarativeContainer):
    """The parts of the API process, built from its settings.

    The async engine is a `Singleton` that the lifespan disposes: an async `Resource` would turn
    every provider that depends on it into one that returns an awaitable.
    """

    settings = providers.Dependency(instance_of=Settings)
    model_registry = providers.Singleton(load_registry, settings.provided.llm)
    async_engine = providers.Singleton(make_async_engine, settings.provided.database)
    sync_engine = providers.Resource(open_sync_engine, settings.provided.database)
    session_factory = providers.Singleton(make_session_factory, async_engine)
    rate_limiter = providers.Singleton(make_limiter, settings.provided.rate_limits, session_factory)
    executor = providers.Singleton(runs.run_executor, settings.provided.runs.run_execution)
    # The answers being written; the event loop keeps no task alive by itself.
    answers: providers.Singleton[set[asyncio.Task[None]]] = providers.Singleton(set)
