"""What the walk of a run hands every node besides the state.

The graph passes it to each node as the context of the run, so a node is given what it writes to,
what it may call and the messages that the run answers, each with its type, instead of looking
them up by name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access import CallMeter

if TYPE_CHECKING:
    from khoailanggraph.domain.change_set import ChangeSet
    from khoailanggraph.modules.model_access import ModelClient, ModelClients, Usage
    from khoailanggraph.modules.workflow.application.ports import (
        DirectiveSink,
        LlmGate,
        Search,
    )
    from khoailanggraph.modules.workflow.application.step_result import (
        NoteStream,
        StepResult,
    )
    from khoailanggraph.settings import AgentSettings, DecisionSettings
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId

# The uploaded documents of a project, by the id of the project, as pages of the corpus.
type ProjectDocuments = Callable[[str], Sequence[Mapping[str, str]]]


@dataclass(frozen=True)
class _AgentMeter(CallMeter):
    """The gate of the run, told which agent its calls are for."""

    gate: LlmGate
    agent: str

    def before_call(self) -> None:
        self.gate.before_call(self.agent)

    def record_text(self, text: str) -> None:
        self.gate.record_text(self.agent, text)

    def record_call(self, model_id: ModelId, usage: Usage) -> None:
        self.gate.record_call(self.agent, model_id, usage)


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
    # Gives the client of the model that an agent calls.
    clients: ModelClients
    research_search: Search
    # Whether a bounded decision model reviews some choices of the agents, and which.
    decisions: DecisionSettings
    # How far the agents go on their own, and how much they read and write.
    limits: AgentSettings
    # Where a node reads what the user asked of a document; without it, nothing was asked.
    directive_sink: DirectiveSink | None = None
    # Where the notes of a step go while it runs; without it, they are only kept with the result.
    note_stream: NoteStream | None = None
    # Counts and limits the calls of the models; without it, they are not counted.
    llm_gate: LlmGate | None = None
    # The model of each role that the run chose, over the default of the role.
    models: Mapping[AgentRole, ModelId] = field(default_factory=dict)
    project_documents: ProjectDocuments | None = None
    # The messages of the thread that the run answers, and the ones before them.
    pending_messages: Sequence[Mapping[str, str]] = ()
    message_history: Sequence[str] = ()

    def client_of(self, agent: str) -> ModelClient:
        """The model of an agent, whose calls count for the run."""
        meter = None if self.llm_gate is None else _AgentMeter(self.llm_gate, agent)
        return self.clients.of_role(agent, self.models, meter)
