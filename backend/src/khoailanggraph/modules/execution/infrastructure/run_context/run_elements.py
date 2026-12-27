"""The factories of the elements of a run context.

Each factory gives one element of the context of every run, and says the class of that element.
The composition root lists the factories; the run adds what each one gives. New data for the nodes
is an element class, a factory for it and a line in that list, so neither the run context nor the
code that builds it changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.execution.infrastructure.run_context.uploaded_hits import (
    uploaded_documents_as_hits,
)
from khoailanggraph.modules.runs import MemoryScope
from khoailanggraph.modules.threads import MessageId
from khoailanggraph.modules.workflow import ResearchSources, ThreadMessages
from khoailanggraph.shared.ids.random_ids import UUID
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.shared.search.contract import DocumentSearch, SearchOptions


class RunScope(Protocol):
    """What a factory reads of one walk of a run."""

    engine: Engine
    walk: RunWalk

    def tool[**P, R](
        self, name: str, call: Callable[P, R], describe: Callable[P, Mapping[str, object]]
    ) -> Callable[P, R]:
        """A tool of the run: each call is an event of the run, and it may take only so long."""
        ...


class RunElementFactory[T](Protocol):
    """Gives one element of the context of each run."""

    def kind(self) -> type[T]:
        """The class of the element, which the nodes ask the run context for."""
        ...

    def element_for(self, run: RunScope) -> T:
        """The element for one walk of a run."""
        ...


@dataclass(frozen=True)
class FixedElementFactory[T](RunElementFactory[T]):
    """An element that is the same for every run, such as a group of settings."""

    element: T

    def kind(self) -> type[T]:
        """The class of the element."""
        return type(self.element)

    def element_for(self, run: RunScope) -> T:  # noqa: ARG002 - the shape of the port
        """The same element for every run."""
        return self.element


class ThreadMessagesFactory(RunElementFactory[ThreadMessages]):
    """The messages of the thread that a run answers, and what came before them: the latest
    summary of the thread, and the messages after it."""

    def kind(self) -> type[ThreadMessages]:  # noqa: PLR6301 - the shape of the port
        """The messages of the thread."""
        return ThreadMessages

    def element_for(self, run: RunScope) -> ThreadMessages:  # noqa: PLR6301 - the shape of the port
        """The messages that wait for the run, and the history before them."""
        walk = run.walk
        summary = walk.memory_summaries.latest(
            MemoryScope(kind=MemoryScopeKind.THREAD, scope_id=walk.thread_id)
        )
        after = None if summary is None else MessageId(summary.last_source_id)
        waiting = {entry["id"] for entry in walk.pending_for_router}
        history = [
            message.history_line()
            for message in walk.thread_messages.reads.messages_after(walk.thread_id, after)
            if str(message.id) not in waiting
        ]
        return ThreadMessages(
            walk.pending_for_router, "" if summary is None else summary.content, history
        )


@dataclass(frozen=True)
class ResearchSourcesFactory(RunElementFactory[ResearchSources]):
    """The search and the uploaded documents of a run, each called as a tool of the run."""

    # A new search for each run, which keeps what it found for that run only.
    new_document_search: Callable[[], DocumentSearch]

    def kind(self) -> type[ResearchSources]:  # noqa: PLR6301 - the shape of the port
        """The sources of the research."""
        return ResearchSources

    def element_for(self, run: RunScope) -> ResearchSources:
        """A new search and the uploads of the project, both as tools of the run."""
        search = run.tool(
            "research_search",
            self.new_document_search().search,
            _search_arguments,
        )
        uploads = run.tool(
            "project_documents",
            lambda project_id: uploaded_documents_as_hits(
                run.engine, ProjectId(UUID(str(project_id)))
            ),
            lambda project_id: {"project_id": str(project_id)},
        )
        return ResearchSources(search, uploads)


def _search_arguments(
    queries: Sequence[str],
    options: SearchOptions | None = None,
    *,
    deadline: float | None = None,  # noqa: ARG001 - the shape of the search
) -> Mapping[str, object]:
    """The arguments of a call of the search, as its event shows them."""
    return {"queries": list(queries), **({"options": dict(options)} if options else {})}
