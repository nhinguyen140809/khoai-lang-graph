"""The adapters of the assistant, for the infrastructure of the other modules and the composition
roots: the service that decides and answers a message, the recorder of the run of a reply, the
settings and the commands that a reply carries."""

from khoailanggraph.modules.assistant.application.answers import UiCommand
from khoailanggraph.modules.assistant.infrastructure import service as assistant_service
from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
from khoailanggraph.modules.assistant.infrastructure.recorder import reply_recorder

__all__ = [
    "AssistantSettings",
    "UiCommand",
    "assistant_service",
    "reply_recorder",
]
