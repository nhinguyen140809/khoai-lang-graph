"""The assistant: the app answers a message about itself, beside the workflow.

A message in the chat is classified before anything else happens. One about the idea or the
documents enters the workflow as it always did; one about the application itself, such as "open
the interview with Minh" or "what is the cost limit here", is answered here, and the commands it
asks for go back to the client. It never writes an artifact, never starts a run and never touches
the graph.

The execution replies to a message through `assistant_service`, which decides and answers while a
`Watcher` follows it, and keeps the messages handed on to the workflow in a `HandedOnLog`;
`adapters` builds both, with the settings and the shapes that the replies carry.
"""

from khoailanggraph.modules.assistant.application.ports import HandedOnLog
from khoailanggraph.modules.assistant.application.reply_outcome import AssistantOutcome
from khoailanggraph.modules.assistant.application.watcher import Watcher
from khoailanggraph.modules.assistant.domain.decisions import DecisionKind, ToolName

__all__ = [
    "AssistantOutcome",
    "DecisionKind",
    "HandedOnLog",
    "ToolName",
    "Watcher",
]
