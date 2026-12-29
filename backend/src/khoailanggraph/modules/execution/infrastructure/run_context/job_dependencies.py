"""The dependencies of a run job and of a reply job besides the database: the settings groups each
one reads and the models it may call. The composition root builds each once per process."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.adapters import model_clients

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.assistant.adapters import AssistantSettings
    from khoailanggraph.modules.execution.application.walk.checkpoints import WalkGraphs
    from khoailanggraph.modules.execution.application.walk.step_calls import CallResults
    from khoailanggraph.modules.execution.infrastructure.run_context.run_elements import (
        RunElementFactory,
    )
    from khoailanggraph.modules.model_access import ModelClients, ModelRegistry
    from khoailanggraph.modules.model_access.adapters import LlmSettings
    from khoailanggraph.modules.runs.adapters import RunSettings
    from khoailanggraph.modules.usage.adapters import UsageSettings
    from khoailanggraph.modules.workflow import AgentSettings


@dataclass(frozen=True)
class RunJobDependencies:
    """What a run job reads: the limits of the run, the default budget, the settings of its agents,
    the factories of the elements of its context, the models of the process, the graphs that its
    walks run, and the store of the calls that their steps keep for a rerun."""

    runs: RunSettings
    usage: UsageSettings
    agents: AgentSettings
    # Each gives one element of the context of every run, of a class of its own.
    element_factories: Sequence[RunElementFactory[object]]
    llm: LlmSettings
    registry: ModelRegistry
    # The graphs of the workflows, compiled with the saver of the states that the walks keep.
    graphs: WalkGraphs
    call_results: CallResults

    def model_clients(self) -> ModelClients:
        """The clients of the models for one run, which builds each of its models once."""
        return model_clients(self.registry, self.llm)


@dataclass(frozen=True)
class ReplyJobDependencies:
    """What a reply job reads: the limits of the runs, the default budget, the settings of the
    assistant, and the models of the process."""

    runs: RunSettings
    usage: UsageSettings
    assistant: AssistantSettings
    llm: LlmSettings
    registry: ModelRegistry

    def model_clients(self) -> ModelClients:
        """The clients of the models for one reply, which builds each of its models once."""
        return model_clients(self.registry, self.llm)
