"""The model access: the only place where chat models are built and called, the registry of the
models that may be chosen, and the usage of each call. This package is the public API of the module:
another package imports only the names below, never a module inside it."""

from khoailanggraph.modules.model_access.application.client import (
    ChatClient,
    ModelCallHooks,
    ModelClients,
)
from khoailanggraph.modules.model_access.domain.model_registry import ModelProfile, ModelRegistry
from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings
from khoailanggraph.modules.model_access.infrastructure.registry_file import load_registry
from khoailanggraph.modules.model_access.infrastructure.tracing import turn_off_langsmith
from khoailanggraph.modules.model_access.infrastructure.usage import (
    Usage,
    add_usage,
    cost_of,
    usage_in,
    usage_of,
    zero_usage,
)

__all__ = [
    "ChatClient",
    "LlmSettings",
    "ModelCallHooks",
    "ModelClients",
    "ModelProfile",
    "ModelRegistry",
    "Usage",
    "add_usage",
    "cost_of",
    "load_registry",
    "turn_off_langsmith",
    "usage_in",
    "usage_of",
    "zero_usage",
]
