"""What the routes take from their request about the models."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from khoailanggraph.llm import ModelRegistry
from khoailanggraph.platform.app_state import state_of


def served_models(request: Request) -> ModelRegistry:
    """The models that the app serves."""
    return state_of(request.app, "model_registry", ModelRegistry)


ServedModels = Annotated[ModelRegistry, Depends(served_models)]
