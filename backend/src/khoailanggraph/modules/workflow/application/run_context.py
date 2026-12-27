"""What the walk of a run hands every node besides the state.

The graph passes it to each node as the context of the run. It holds what every step uses: the
changes of the step, where its result goes, the models, and where its notes and directives go.
Everything else that a node reads is an element of the context, kept by its class as the elements
of a coroutine context are kept by their key: a node asks for the element it reads by its class,
and new data for the nodes is a class of its own that the run adds, so this class does not change
for it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.workflow.application.ports import (
        DecisionLedger,
        DirectiveSink,
        MemorySummaries,
        RunModelClients,
        Search,
        StepRecaps,
        UserDecisions,
    )
    from khoailanggraph.modules.workflow.application.step_result import (
        NoteStream,
        StepResult,
    )
    from khoailanggraph.shared.agents.middleware.replay import CallStore
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.search.contract import SearchHit

# The uploaded documents of a project, by the id of the project, as search hits of the corpus.
type UploadedDocuments = Callable[[str], Sequence[SearchHit]]

# The elements of a run context, each under its own class.
type RunElements = Mapping[type[object], object]


def run_elements(*elements: object) -> RunElements:
    """The elements, each under its class; a later element of a class replaces an earlier one."""
    return {type(element): element for element in elements}


@dataclass(frozen=True)
class RunContext:
    """What the nodes of one run are handed."""

    run_id: str
    # A new change set for the step that begins, over the project as the earlier steps left it.
    # The step reads and writes the project through it, and hands it in with its result; whoever
    # runs the steps saves it when the step succeeds and drops it otherwise.
    open_changes: Callable[[], ChangeSet]
    # Takes the result of each step, which whoever runs the steps records.
    keep_result: Callable[[StepResult], None]
    # The models that the agents and the decisions of the run call.
    model_clients: RunModelClients
    # Where a node reads what the user asked of a document; without it, nothing was asked.
    directive_sink: DirectiveSink | None = None
    # What the earlier steps did; without it, a step remembers none of them.
    step_recaps: StepRecaps | None = None
    # What the user answered to the questions of the agents; without it, a step reads only the
    # answers that the state of the run keeps.
    decision_ledger: DecisionLedger | None = None
    # How a step asks the user and waits for the answer; without it, no step can ask.
    user_decisions: UserDecisions | None = None
    # The summaries of the conversations that the steps read; without it, a step reads every part
    # of them word for word.
    memory_summaries: MemorySummaries | None = None
    # Where the notes of a step go while it runs; without it, they are only kept with the result.
    note_stream: NoteStream | None = None
    # Where a step keeps the calls of its loops for a rerun after its process stopped; without it,
    # a rerun calls again.
    kept_calls: CallStore | None = None
    # The ids of the messages of the user that wait for the run, read at each safe point.
    waiting_message_ids: Callable[[], list[str]] | None = None
    elements: RunElements = field(default_factory=dict)

    def client_of(self, agent: AgentRole) -> ModelClient:
        """The model of an agent, whose calls count for the run."""
        return self.model_clients.client_of(agent)

    def element[T](self, kind: type[T]) -> T:
        """The element of a class. Raises `LookupError` when the run did not add one."""
        found = self.elements.get(kind)
        if isinstance(found, kind):
            return found
        raise LookupError(kind.__name__)

    def with_elements(self, *elements: object) -> RunContext:
        """The same context, with the given elements in place of those of the same class."""
        return replace(self, elements={**self.elements, **run_elements(*elements)})


@dataclass(frozen=True)
class ResearchSources:
    """Where the research of a run finds its pages: the search, and the documents that the user
    uploaded to the project."""

    search: Search
    # Without it, the research reads no uploaded document.
    uploaded_documents: UploadedDocuments | None = None


@dataclass(frozen=True)
class ThreadMessages:
    """The messages of the thread that the run answers, and what came before them: the summary of
    the older messages (empty without one), and the lines of the messages after it."""

    pending: Sequence[Mapping[str, str]] = ()
    history_summary: str = ""
    history: Sequence[str] = ()


@dataclass(frozen=True)
class WorkflowVersion:
    """The version of the definition that the run froze when it started, which its nodes read the
    graph and the rules of."""

    number: int
