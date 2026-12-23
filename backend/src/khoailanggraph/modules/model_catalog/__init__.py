"""The catalog of the models that a user may pick for the agent roles."""

from khoailanggraph.features.model_catalog.dependencies import MODEL_REGISTRY, ServedModels
from khoailanggraph.features.model_catalog.router import router

__all__ = ["MODEL_REGISTRY", "ServedModels", "router"]
