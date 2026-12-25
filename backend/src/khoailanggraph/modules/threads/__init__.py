"""The threads of a project: the conversations in which the user writes to the agents. Other
modules read a thread through the facade, and a route that names a thread guards it with
`OwnedThreadSnapshot` or `OwnsThread`."""

from khoailanggraph.modules.threads.application.facade import ThreadsFacade, ThreadSnapshot
from khoailanggraph.modules.threads.application.ports import (
    ThreadRunOverview,
    UnfinishedThreadRuns,
)
from khoailanggraph.modules.threads.domain.message import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.domain.thread import ThreadStage
from khoailanggraph.modules.threads.infrastructure.dependencies import (
    OwnedThreadSnapshot,
    OwnsThread,
)
from khoailanggraph.modules.threads.infrastructure.facade import threads_facade

__all__ = [
    "MessageAuthor",
    "MessageDelivery",
    "OwnedThreadSnapshot",
    "OwnsThread",
    "ThreadRunOverview",
    "ThreadSnapshot",
    "ThreadStage",
    "ThreadsFacade",
    "UnfinishedThreadRuns",
    "threads_facade",
]
