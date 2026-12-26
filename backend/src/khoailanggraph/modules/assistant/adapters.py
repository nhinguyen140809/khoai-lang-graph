"""The adapters of the assistant, for the infrastructure of the other modules and the composition
roots: the service that decides and answers a message, the recorder of the run of a reply, the port
through which it tells the run what it does, the settings and the commands that a reply carries."""

from khoailanggraph.modules.assistant.infrastructure import recorder as assistant_recorder
from khoailanggraph.modules.assistant.infrastructure import service as assistant_service
from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
from khoailanggraph.modules.assistant.infrastructure.schemas import UiCommand
from khoailanggraph.modules.assistant.infrastructure.watcher import Watcher

__all__ = [
    "AssistantSettings",
    "UiCommand",
    "Watcher",
    "assistant_recorder",
    "assistant_service",
]
