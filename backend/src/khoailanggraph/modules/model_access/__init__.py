"""The model access: the only place where chat models are built and called, the registry of the
models that may serve, and the usage of each call. This package is the public API of the module:
another package imports only the names below, never a module inside it."""

from khoailanggraph.modules.model_access.client import (
    CallMeter,
    ModelClient,
    ModelClients,
)
from khoailanggraph.modules.model_access.note_stream import (
    NoteStream,
    fit_note,
)
from khoailanggraph.modules.model_access.registry import (
    ModelProfile,
    ModelRegistry,
    load_registry,
)
from khoailanggraph.modules.model_access.tracing import turn_off_langsmith
from khoailanggraph.modules.model_access.usage import (
    Usage,
    add_usage,
    cost_of,
    usage_of,
    zero_usage,
)

__all__ = [
    "CallMeter",
    "ModelClient",
    "ModelClients",
    "ModelProfile",
    "ModelRegistry",
    "NoteStream",
    "Usage",
    "add_usage",
    "cost_of",
    "fit_note",
    "load_registry",
    "turn_off_langsmith",
    "usage_of",
    "zero_usage",
]
