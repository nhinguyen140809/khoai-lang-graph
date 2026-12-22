"""What the routes take from their request about the models."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from khoailanggraph.llm import ModelRegistry
from khoailanggraph.platform.app_state import AppKey, state_of

# The models that the process serves, read once when it starts.
MODEL_REGISTRY: AppKey[ModelRegistry] = AppKey("model_registry")


def served_models(request: Request) -> ModelRegistry:
    """The models that the app serves."""
    return state_of(request.app, MODEL_REGISTRY)


ServedModels = Annotated[ModelRegistry, Depends(served_models)]
