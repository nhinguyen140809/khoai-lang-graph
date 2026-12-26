"""The models of one run, as the steps of the workflow call them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.model_access import ModelCallHooks, ModelClients
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId


class HookedModelClients(workflow.RunModelClients):
    """The clients of the models of a run: the model of each role that the run chose, and the hooks
    that every call reports to. Without hooks, the calls are not counted."""

    def __init__(
        self,
        clients: ModelClients,
        models: Mapping[AgentRole, ModelId],
        call_hooks: ModelCallHooks | None,
    ) -> None:
        self._clients = clients
        self._models = models
        self._call_hooks = call_hooks

    def client_of(self, agent: AgentRole) -> ModelClient:
        """The model of an agent: the one the run chose for its role, or the default of the
        role."""
        return self._clients.of_role(agent, self._models, self._call_hooks)

    def client_of_model(self, model_id: ModelId | None) -> ModelClient:
        """A model by its id; the default model when the id is None."""
        chosen = model_id if model_id is not None else self._clients.default_model_id
        return self._clients.of_model(chosen, self._call_hooks)
