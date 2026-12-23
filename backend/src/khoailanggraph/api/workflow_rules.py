"""The rules of the latest workflow definition, in the shape that the ports of the modules ask
for them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.agents.requirements_engineering import latest_definition

if TYPE_CHECKING:
    from khoailanggraph.llm import ModelRegistry
    from khoailanggraph.modules.accounts.application.ports import RunDefaultsRules
    from khoailanggraph.shared.types.agent_role import AgentRole

# The field that the workflow names in a problem of a model setting.
_MODELS_FIELD = "models"


class LatestAgentRoles:
    """The agent roles of the latest definition, and the models of the registry that may serve
    each."""

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    def role_names(self) -> list[str]:  # noqa: PLR6301 - implements a port
        """The names of the agent roles."""
        return latest_definition().roles.role_names()

    def model_problems(self, agent_role: AgentRole, model_id: str) -> list[str]:
        """Why the model may not serve the agent role; empty when it may."""
        problems = latest_definition().roles.model_problems(
            _MODELS_FIELD, {agent_role: model_id}, self._registry
        )
        return [problem["message"] for problem in problems]


def latest_run_defaults_rules() -> RunDefaultsRules:
    """The rules that run defaults follow in the latest definition."""
    return latest_definition().run_defaults_rules
