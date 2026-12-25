"""What the walk of a run hands every node besides the state.

The graph passes it to each node as the context of the run, so a node is given what it writes to,
what it may call and the messages that the run answers, each with its type, instead of looking
them up by name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_set import ChangeSet
    from khoailanggraph.modules.workflow.application.ports import (
        DirectiveSink,
        RunModelClients,
        Search,
    )
    from khoailanggraph.modules.workflow.application.step_result import (
        NoteStream,
        StepResult,
    )
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.search.contract import SearchHit
    from khoailanggraph.shared.settings import AgentSettings, DecisionSettings
    from khoailanggraph.shared.types.agent_role import AgentRole

# The uploaded documents of a project, by the id of the project, as search hits of the corpus.
type UploadedDocuments = Callable[[str], Sequence[SearchHit]]


@dataclass(frozen=True)
class RunContext:
    """What the nodes of one run are handed."""

    run_id: str
    # The changes of the step that runs. Whoever runs the steps saves them and empties the set
    # when a step ends; until then, the nodes read the project as the changes leave it.
    changes: ChangeSet
    # Takes the result of each step, which whoever runs the steps records.
    keep_result: Callable[[StepResult], None]
    # How many of the last messages of an interview a model reads.
    max_interview_messages: int
    # The models that the agents and the decisions of the run call.
    model_clients: RunModelClients
    research_search: Search
    # Whether a bounded decision model reviews some choices of the agents, and which.
    decisions: DecisionSettings
    # How far the agents go on their own, and how much they read and write.
    limits: AgentSettings
    # Where a node reads what the user asked of a document; without it, nothing was asked.
    directive_sink: DirectiveSink | None = None
    # Where the notes of a step go while it runs; without it, they are only kept with the result.
    note_stream: NoteStream | None = None
    uploaded_documents: UploadedDocuments | None = None
    # The messages of the thread that the run answers, and the ones before them.
    pending_messages: Sequence[Mapping[str, str]] = ()
    message_history: Sequence[str] = ()

    def client_of(self, agent: AgentRole) -> ModelClient:
        """The model of an agent, whose calls count for the run."""
        return self.model_clients.client_of(agent)
