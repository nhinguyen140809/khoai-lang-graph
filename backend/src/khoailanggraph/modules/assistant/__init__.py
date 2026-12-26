"""The assistant: the app answers a message about itself, beside the workflow.

A message in the chat is classified before anything else happens. One about the idea or the
documents enters the workflow as it always did; one about the application itself, such as "open
the interview with Minh" or "what is the cost limit here", is answered here, and the commands it
asks for go back to the client. It never writes an artifact, never starts a run and never touches
the graph.

The execution replies to a message through `assistant_service`, which decides and answers, and
`assistant_recorder`, which keeps the run of the reply.
"""

from khoailanggraph.modules.assistant.domain.decisions import DecisionKind, ToolName
from khoailanggraph.modules.assistant.infrastructure import recorder as assistant_recorder
from khoailanggraph.modules.assistant.infrastructure import service as assistant_service
from khoailanggraph.modules.assistant.infrastructure.assistant_settings import AssistantSettings
from khoailanggraph.modules.assistant.infrastructure.schemas import UiCommand
from khoailanggraph.modules.assistant.infrastructure.watcher import Watcher

__all__ = [
    "AssistantSettings",
    "DecisionKind",
    "ToolName",
    "UiCommand",
    "Watcher",
    "assistant_recorder",
    "assistant_service",
]
