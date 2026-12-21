"""What the walk of a run hands every node besides the state.

The graph passes it to each node as the context of the run, so a node is given what it writes to,
what it may call and the messages that the run answers, each with its type, instead of looking
them up by name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.corpus_search import Search
    from khoailanggraph.agents.requirements_engineering.ports import (
        ArtifactSink,
        DirectiveSink,
        LlmGate,
    )
    from khoailanggraph.settings import AgentSettings, DecisionSettings

# The uploaded documents of a project, by the id of the project, as pages of the corpus.
type ProjectDocuments = Callable[[str], Sequence[Mapping[str, str]]]


@dataclass(frozen=True)
class RunContext:
    """What the nodes of one run are handed."""

    run_id: str
    # Where a node writes the documents and the links of the project.
    artifact_sink: ArtifactSink
    # How many of the last messages of an interview a model reads.
    max_interview_messages: int
    research_search: Search
    # Whether a bounded decision model reviews some choices of the agents, and which.
    decisions: DecisionSettings
    # How far the agents go on their own, and how much they read and write.
    limits: AgentSettings
    # Where a node reads what the user asked of a document; without it, nothing was asked.
    directive_sink: DirectiveSink | None = None
    # Counts and limits the calls of the models; without it, they are not counted.
    llm_gate: LlmGate | None = None
    # The model of each role that the run chose, over the default of the role.
    models: Mapping[str, str] = field(default_factory=dict)
    project_documents: ProjectDocuments | None = None
    # The messages of the thread that the run answers, and the ones before them.
    pending_messages: Sequence[Mapping[str, str]] = ()
    message_history: Sequence[str] = ()
