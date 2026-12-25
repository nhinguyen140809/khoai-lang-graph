"""The dependencies of a run job and of a reply job besides the database: the settings groups each
one reads and the models it may call. The composition root builds each once per process."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access import ModelClients

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.model_access import ModelRegistry
    from khoailanggraph.shared.search.contract import DocumentSearch
    from khoailanggraph.shared.settings import (
        AgentSettings,
        AssistantSettings,
        DecisionSettings,
        LlmSettings,
        RunSettings,
    )


@dataclass(frozen=True)
class RunJobDependencies:
    """What a run job reads: the limits of the run, the settings of its agents, the search that its
    research builds once per run, and the models of the process."""

    runs: RunSettings
    agents: AgentSettings
    decisions: DecisionSettings
    new_document_search: Callable[[], DocumentSearch]
    llm: LlmSettings
    registry: ModelRegistry

    def model_clients(self) -> ModelClients:
        """The clients of the models for one run, which builds each of its models once."""
        return ModelClients(self.registry, self.llm)


@dataclass(frozen=True)
class ReplyJobDependencies:
    """What a reply job reads: the limits of the runs, the settings of the assistant, and the models
    of the process."""

    runs: RunSettings
    assistant: AssistantSettings
    llm: LlmSettings
    registry: ModelRegistry

    def model_clients(self) -> ModelClients:
        """The clients of the models for one reply, which builds each of its models once."""
        return ModelClients(self.registry, self.llm)
