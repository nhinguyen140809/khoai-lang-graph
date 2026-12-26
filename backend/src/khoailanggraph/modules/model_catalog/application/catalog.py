"""The catalog of the models that a user may pick."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.model_catalog.domain.offered_model import CatalogEntry
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from khoailanggraph.modules.model_catalog.application.ports import (
        OfferedModels,
        WorkflowRoleNames,
    )


class ModelCatalog:
    """The models that a user may pick, each with the agent roles it may serve."""

    def __init__(
        self, offered_models: OfferedModels, workflow_role_names: WorkflowRoleNames
    ) -> None:
        self._offered_models = offered_models
        self._workflow_role_names = workflow_role_names

    def entries(self) -> list[CatalogEntry]:
        """Every offered model, ordered by its id."""
        workflow_roles = tuple(AgentRole(name) for name in self._workflow_role_names())
        return [
            CatalogEntry(model, model.served_roles(workflow_roles))
            for model in sorted(self._offered_models(), key=lambda model: model.model_id)
        ]
