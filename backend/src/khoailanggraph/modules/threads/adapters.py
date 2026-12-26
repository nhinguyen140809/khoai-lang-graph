"""The adapters of the threads, for the infrastructure of the other modules and the composition
roots: the facade and the message stores over the database session of the caller, awaited or not,
and the guards of a route that names a thread."""

from khoailanggraph.modules.threads.infrastructure.api.dependencies import (
    OwnedThreadSnapshot,
    OwnsThread,
)
from khoailanggraph.modules.threads.infrastructure.facade import threads_facade
from khoailanggraph.modules.threads.infrastructure.messages.async_message_store import (
    async_thread_message_store,
)
from khoailanggraph.modules.threads.infrastructure.messages.message_store import (
    thread_message_store,
)

__all__ = [
    "OwnedThreadSnapshot",
    "OwnsThread",
    "async_thread_message_store",
    "thread_message_store",
    "threads_facade",
]
