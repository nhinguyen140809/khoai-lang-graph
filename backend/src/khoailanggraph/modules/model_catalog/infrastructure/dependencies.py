"""What the routes take from their request about the models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.model_access import ModelRegistry
from khoailanggraph.modules.model_catalog.application.catalog import ModelCatalog
from khoailanggraph.modules.model_catalog.application.ports import (  # noqa: TC001 - the dataclass reads its annotations at run time
    OfferedModels,
    WorkflowRoleNames,
)
from khoailanggraph.shared.http.state.app_state import AppKey, state_of

# The models that the process serves, read once when it starts.
MODEL_REGISTRY: AppKey[ModelRegistry] = AppKey("model_registry")


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCatalogPorts:
    """The ports of the catalog that the composition root fills."""

    offered_models: OfferedModels
    workflow_role_names: WorkflowRoleNames


MODEL_CATALOG_PORTS: AppKey[ModelCatalogPorts] = AppKey("model_catalog_ports")


def served_models(request: Request) -> ModelRegistry:
    """The models that the app serves."""
    return state_of(request.app, MODEL_REGISTRY)


def model_catalog(request: Request) -> ModelCatalog:
    """The catalog of the models that a user may pick."""
    ports = state_of(request.app, MODEL_CATALOG_PORTS)
    return ModelCatalog(ports.offered_models, ports.workflow_role_names)


ServedModels = Annotated[ModelRegistry, Depends(served_models)]
Catalog = Annotated[ModelCatalog, Depends(model_catalog)]
