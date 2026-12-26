"""The adapters of the model catalog, for the infrastructure of the other modules and the
composition roots: the dependency that gives a route the models that the app serves."""

from khoailanggraph.modules.model_catalog.infrastructure.dependencies import ServedModels

__all__ = [
    "ServedModels",
]
