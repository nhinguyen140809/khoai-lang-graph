"""The model access: the only place where chat models are called, the registry of the models that
may be chosen, and what the tokens of a call cost. This package is the public API of the module and
holds no framework; its adapters are in `adapters`."""

from khoailanggraph.modules.model_access.application.call_hooks import SummingCallHooks
from khoailanggraph.modules.model_access.application.client import (
    ModelCallHooks,
    ModelClients,
)
from khoailanggraph.modules.model_access.domain.call_cost import cost_of
from khoailanggraph.modules.model_access.domain.model_registry import ModelProfile, ModelRegistry

__all__ = [
    "ModelCallHooks",
    "ModelClients",
    "ModelProfile",
    "ModelRegistry",
    "SummingCallHooks",
    "cost_of",
]
