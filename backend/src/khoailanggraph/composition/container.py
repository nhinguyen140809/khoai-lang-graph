"""What the API process builds once and shares between its requests and the runs it walks.

Only the entry point reads this container. The routes read a value through its key in
`platform.app_state`, which `keep_container` gives the providers here; a class takes what it needs
through its constructor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from dependency_injector import providers

from khoailanggraph.composition.adapters.offered_models import RegistryOfferedModels
from khoailanggraph.composition.adapters.workflow_rules import (
    LatestAgentRoles,
    LatestRunDefaultsRules,
    latest_export_templates,
)
from khoailanggraph.composition.process_container import ProcessContainer
from khoailanggraph.composition.project_data_erasers import project_data_erasers
from khoailanggraph.modules.accounts.infrastructure.auth.session_reader import AccountSessionReader
from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    ACCOUNT_PORTS,
    AUTH_SETTINGS,
    AccountPorts,
)
from khoailanggraph.modules.artifacts import layout_of
from khoailanggraph.modules.artifacts.adapters import SqlItemCounts
from khoailanggraph.modules.artifacts.infrastructure.api.dependencies import (
    ARTIFACT_PORTS,
    ArtifactPorts,
)
from khoailanggraph.modules.execution import adapters as execution_adapters
from khoailanggraph.modules.exports.infrastructure.api.dependencies import EXPORT_PORTS, ExportPorts
from khoailanggraph.modules.model_catalog.infrastructure.dependencies import (
    MODEL_CATALOG_PORTS,
    MODEL_REGISTRY,
    ModelCatalogPorts,
)
from khoailanggraph.modules.projects.infrastructure.dependencies import (
    PROJECT_PORTS,
    ProjectPorts,
)
from khoailanggraph.modules.runs.adapters import (
    SqlProjectRuns,
    SqlRunOverview,
    SqlThreadRunOverview,
    SqlUnfinishedRuns,
    SqlUnfinishedThreadRuns,
)
from khoailanggraph.modules.runs.infrastructure.api.dependencies import (
    RUN_PORTS,
    RUN_SETTINGS,
    RunPorts,
)
from khoailanggraph.modules.threads.infrastructure.api.dependencies import THREAD_PORTS, ThreadPorts
from khoailanggraph.modules.trace_links.infrastructure.dependencies import (
    TRACE_LINK_PORTS,
    TraceLinkPorts,
)
from khoailanggraph.modules.usage.infrastructure.dependencies import USAGE_SETTINGS
from khoailanggraph.modules.workflow import latest_link_types
from khoailanggraph.shared.database.db import make_async_engine, make_session_factory
from khoailanggraph.shared.http.rate_limit import RATE_LIMITER, make_limiter
from khoailanggraph.shared.http.session.session_reading import SESSION_READER
from khoailanggraph.shared.http.state.app_state import (
    PLATFORM_SETTINGS,
    SESSION_FACTORY,
    SYNC_ENGINE,
    AppKey,
    AppState,
    keep_state,
    state_of,
)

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
    run_defaults_rules = providers.Singleton(LatestRunDefaultsRules)
    executor = providers.Singleton(
        execution_adapters.run_executor, ProcessContainer.settings.provided.runs.run_execution
    )
    in_process_jobs = providers.Singleton(
        execution_adapters.in_process_jobs,
        ProcessContainer.sync_engine,
        ProcessContainer.run_job_dependencies,
        ProcessContainer.reply_job_dependencies,
        ProcessContainer.settings.provided.database,
        ProcessContainer.settings.provided.worker,
    )
    # The replies being written; the event loop keeps no task alive by itself.
    reply_tasks: providers.Singleton[set[asyncio.Task[None]]] = providers.Singleton(set)
    run_dispatcher = providers.Singleton(
        execution_adapters.run_dispatcher,
        run_job_dependencies=ProcessContainer.run_job_dependencies,
        reply_job_dependencies=ProcessContainer.reply_job_dependencies,
        engine=ProcessContainer.sync_engine,
        open_session=session_factory,
        executor=executor,
        in_process=in_process_jobs,
        reply_tasks=reply_tasks,
    )


# The container itself, for the entry point and the tests that build the app.
CONTAINER: AppKey[AppContainer] = AppKey("container")


def keep_container(app: FastAPI, container: AppContainer) -> None:
    """Provide each value that the app reads under its key, from the providers of the container."""
    state = AppState()
    CONTAINER.provide(state, lambda: container)
    PLATFORM_SETTINGS.provide(state, container.settings)
    AUTH_SETTINGS.provide(state, lambda: container.settings().auth)
    RUN_SETTINGS.provide(state, lambda: container.settings().runs)
    USAGE_SETTINGS.provide(state, lambda: container.settings().usage)
    SESSION_FACTORY.provide(state, container.session_factory)
    SYNC_ENGINE.provide(state, container.sync_engine)
    RATE_LIMITER.provide(state, container.rate_limiter)
    SESSION_READER.provide(state, container.session_reader)
    # Each module reads the ports that it declares under one key; the constructors list every
    # port, so a port that the root leaves out fails the type check.
    ACCOUNT_PORTS.provide(
        state,
        lambda: AccountPorts(
            run_defaults_rules=container.run_defaults_rules(), agent_roles=container.agent_roles()
        ),
    )
    PROJECT_PORTS.provide(
        state,
        lambda: ProjectPorts(
            run_overview=SqlRunOverview,
            unfinished_runs=SqlUnfinishedRuns,
            item_counts=SqlItemCounts,
            data_erasers=project_data_erasers(),
            run_defaults_rules=container.run_defaults_rules(),
            agent_roles=container.agent_roles(),
        ),
    )
    THREAD_PORTS.provide(
        state,
        lambda: ThreadPorts(
            run_overview=SqlThreadRunOverview, unfinished_runs=SqlUnfinishedThreadRuns
        ),
    )
    TRACE_LINK_PORTS.provide(
        state,
        lambda: TraceLinkPorts(link_types=latest_link_types),
    )
    ARTIFACT_PORTS.provide(
        state,
        lambda: ArtifactPorts(
            project_runs=SqlProjectRuns,
            workflow_documents=execution_adapters.latest_workflow_documents(),
        ),
    )
    EXPORT_PORTS.provide(
        state,
        lambda: ExportPorts(
            export_templates=latest_export_templates,
            link_types=latest_link_types,
            kind_layouts=layout_of,
        ),
    )
    MODEL_CATALOG_PORTS.provide(
        state,
        lambda: ModelCatalogPorts(
            offered_models=RegistryOfferedModels(container.model_registry()),
            workflow_role_names=container.agent_roles().role_names,
        ),
    )
    MODEL_REGISTRY.provide(state, container.model_registry)
    RUN_PORTS.provide(
        state,
        lambda: RunPorts(
            run_dispatcher=container.run_dispatcher(),
            kept_states=execution_adapters.CheckpointKeptRunStates(container.workflow_graphs()),
            kept_calls=execution_adapters.StoreKeptRunCalls(container.call_results()),
        ),
    )
    execution_adapters.RUN_DISPATCHER.provide(state, container.run_dispatcher)
    keep_state(app, state)


def container_of(app: FastAPI) -> AppContainer:
    """The container of the app."""
    return state_of(app, CONTAINER)
