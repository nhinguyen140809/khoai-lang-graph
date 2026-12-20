"""The provider-agnostic model layer: the only place chat models are built."""

from khoailanggraph.llm.client import CallMeter, ModelClient, client_of_model, client_of_role
from khoailanggraph.llm.factory import (
    ChatModel,
    build_chat_model,
    chat_model_of,
    get_chat_model,
    options_without_reasoning,
    reset_model_cache,
    resolve_model_id,
)
from khoailanggraph.llm.registry import ModelProfile, ModelRegistry, load_registry
from khoailanggraph.llm.tracing import turn_off_langsmith

__all__ = [
    "CallMeter",
    "ChatModel",
    "ModelClient",
    "ModelProfile",
    "ModelRegistry",
    "build_chat_model",
    "chat_model_of",
    "client_of_model",
    "client_of_role",
    "get_chat_model",
    "load_registry",
    "options_without_reasoning",
    "reset_model_cache",
    "resolve_model_id",
    "turn_off_langsmith",
]
