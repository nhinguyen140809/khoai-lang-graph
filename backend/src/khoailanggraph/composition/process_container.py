"""What every process builds from its settings: the models it serves, the engine its jobs write
with, the saver of the states that the walks of runs keep, the store of the calls that their steps
keep for a rerun, and the dependencies of a run job and of a reply job.

The container of the API and the container of the worker extend this one; nothing else reads it.
"""

from __future__ import annotations

from dependency_injector import containers, providers

from khoailanggraph.composition.document_search import new_document_search
from khoailanggraph.composition.settings import Settings
from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.adapters import (
    CheckpointSaverFactory,
    FixedElementFactory,
    JevDecisionModel,
    ReplyJobDependencies,
    ResearchSourcesFactory,
    RunJobDependencies,
    ThreadMessagesFactory,
    WorkflowGraphs,
    open_call_results,
)
from khoailanggraph.modules.model_access.adapters import load_registry
from khoailanggraph.shared.database.db import open_sync_engine


class ProcessContainer(containers.DeclarativeContainer):
    """What the API and the worker share, built once per process."""

    settings = providers.Dependency(instance_of=Settings)
    model_registry = providers.Singleton(load_registry, settings.provided.llm)
    sync_engine = providers.Resource(open_sync_engine, settings.provided.database)
    checkpoint_saver_factory = providers.Singleton(
        CheckpointSaverFactory, settings.provided.checkpoints, settings.provided.database
    )
    checkpoint_saver = providers.Resource(CheckpointSaverFactory.open, checkpoint_saver_factory)
    workflow_graphs = providers.Singleton(WorkflowGraphs, checkpoint_saver)
    call_results = providers.Resource(
        open_call_results, settings.provided.checkpoints, settings.provided.database
    )
    run_job_dependencies = providers.Singleton(
        RunJobDependencies,
        runs=settings.provided.runs,
        usage=settings.provided.usage,
        agents=settings.provided.agents,
        element_factories=providers.List(
            providers.Factory(FixedElementFactory, settings.provided.agents),
            providers.Factory(FixedElementFactory, settings.provided.decisions),
            providers.Factory(
                FixedElementFactory, workflow.DecisionProviders(jev=JevDecisionModel)
            ),
            providers.Factory(ThreadMessagesFactory),
            providers.Factory(
                ResearchSourcesFactory,
                providers.Callable(
                    new_document_search,
                    settings.provided.research,
                    settings.provided.runs.provided.tool_timeout,
                ),
            ),
        ),
        llm=settings.provided.llm,
        registry=model_registry,
        graphs=workflow_graphs,
        call_results=call_results,
    )
    reply_job_dependencies = providers.Singleton(
        ReplyJobDependencies,
        runs=settings.provided.runs,
        usage=settings.provided.usage,
        assistant=settings.provided.assistant,
        llm=settings.provided.llm,
        registry=model_registry,
    )
