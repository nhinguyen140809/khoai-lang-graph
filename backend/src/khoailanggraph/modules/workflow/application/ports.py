"""The ports the graph needs from the world outside it (ports.py of the docs).

`EntryReader` and `DirectiveSink` are Protocols: the graph declares what it
needs and never imports a feature. What a node writes to the artifacts goes to
the change set of its step, which the same domain rules govern as the edits
of the API, so what an agent produces and what the API validates cannot
disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypedDict, runtime_checkable

from khoailanggraph.shared.kernel.workflow_kinds import (  # noqa: TC001 - the state of a workflow reads the annotations of `ArtifactRef` at run time
    ArtifactKind,
)
from khoailanggraph.shared.types.errors import AppError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from datetime import datetime

    from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
    from khoailanggraph.shared.agents.memory import MemorySummaryRecord
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.directive_item import DirectiveItem
    from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
    from khoailanggraph.shared.kernel.directive_source import DirectiveSource
    from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.step_recap import StepRecap
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
    from khoailanggraph.shared.search.contract import SearchOptions, SearchResult
    from khoailanggraph.shared.types.model_id import ModelId


class Search(Protocol):
    """Searches for some queries, with the options of the search tool when there are any."""

    def __call__(
        self, queries: Sequence[str], options: SearchOptions | None = None, /
    ) -> SearchResult:
        """The documents found for the queries, the best first."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionRequest:
    """What a step asks the user: the prompt, the options and the questions, and the documents
    under review, as the JSON entries of the definition."""

    node: NodeId
    prompt: str
    options: Sequence[Mapping[str, object]]
    questions: Sequence[Mapping[str, object]]
    review_artifacts: Sequence[Mapping[str, object]]


@dataclass(frozen=True, slots=True, kw_only=True)
class UserDecision:
    """What the user decided: the id of the decision, the option, their words and the answers to
    the questions by their key."""

    decision_id: str
    option: str
    feedback: str
    answers: Mapping[str, Mapping[str, object]]


class UserDecisions(Protocol):
    """Asks the user from inside a step."""

    def decision_on(self, request: DecisionRequest) -> UserDecision:
        """What the user decided on `request`. The first time, the run stops to wait for the user
        and this raises `StepWaitsForUser`; once the user answered, the step runs again and the
        same call gives back the decision."""
        ...


class RunLimitError(AppError):
    """A limit of the run or of the user stopped the next call to a model.

    `code` is the error code the run fails with.
    """


class LinkRecord(TypedDict):
    """One outgoing trace link of an item, in prompt-view form."""

    link_type: LinkType
    """The keys of the linked items (or {message, quote} objects for evidence)."""
    targets: list[str]
    """Exact words on the target side for evidence links (else empty)."""
    quotes: dict[str, str]


class ItemRecord(TypedDict):
    """An item as the graph reads it: identity, content and outgoing links."""

    item_id: str
    kind: ItemKind
    key: str
    version: int
    review_status: ReviewStatus
    content: dict[str, object]
    links: list[LinkRecord]


class ArtifactRef(TypedDict):
    """The reference that the state keeps of an artifact: what it is, and the version read."""

    artifact_id: str
    kind: ArtifactKind
    title: str
    version: int


class ArtifactRecord(TypedDict):
    """An artifact as the graph reads it, with its items in outline order."""

    artifact_id: str
    kind: ArtifactKind
    title: str
    version: int
    review_status: ReviewStatus
    content: dict[str, object]
    items: list[ItemRecord]


class ArtifactDirectiveRecord(TypedDict):
    """One recorded directive as a re-entering node reads it (§2.1)."""

    id: str
    kind: DirectiveKind
    source: DirectiveSource
    target_node: NodeId
    instruction: str
    iteration: int
    item_ids: list[str]
    # A step of the node it is for received it, in this run or the run that this one retries.
    consumed: bool


class EntryReader(Protocol):
    """The artifacts and the items of a project, as a node reads them."""

    def read_artifact(
        self,
        project_id: str,
        kind: ArtifactKind,
        *,
        subject_id: str | None = None,
    ) -> ArtifactRecord | None:
        """The current artifact of `kind` (of the given subject), or None."""
        ...

    def read_artifact_refs(self, project_id: str, kind: ArtifactKind) -> list[ArtifactRef]:
        """The references to every artifact of `kind`, the oldest first."""
        ...

    def read_item(self, item_id: str) -> ItemRecord:
        """One item at its current version."""
        ...

    def read_items(self, artifact_id: str) -> list[ItemRecord]:
        """All items of one artifact, in outline order."""
        ...


@runtime_checkable
class DirectiveSink(Protocol):
    """Where node-issued directives are recorded, so the UI can explain loops."""

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: DirectiveKind,
        *,
        target_node: NodeId,
        source: DirectiveSource,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
        decision_id: str | None = None,
    ) -> str:
        """Record one directive (`rework` or `intent`), issued by the step or by the decision
        `decision_id` of the user; returns its id."""
        ...

    def read_directive(self, directive_id: str) -> ArtifactDirectiveRecord | None:
        """One directive, for the nodes that re-enter a stage."""
        ...


class RecapRecord(TypedDict):
    """What an earlier step did, as a later step reads it."""

    step_id: str
    agent_role: AgentRole
    sequence: int
    # False for a step of an earlier run of the project.
    in_this_run: bool
    recap: StepRecap


class StepRecaps(Protocol):
    """What the earlier steps that succeeded did, read in the transaction of the walk."""

    def recaps_of_run(self, run_id: str, roles: Sequence[AgentRole]) -> list[RecapRecord]:
        """The recaps of the steps of `roles` in the run, the first step first."""
        ...

    def recaps_of_earlier_runs(self, run_id: str, role: AgentRole, runs: int) -> list[RecapRecord]:
        """The recaps of the steps of `role` in the last `runs` runs of the project before this
        one, the oldest run first."""
        ...


class DecisionLedgerEntry(TypedDict):
    """One answer of the user to a question that an agent asked, as the steps read it.

    `question` is the question as it was asked, with its choices; `answer` is what the user
    answered, None when they left the question and so took its default."""

    question_key: str
    question: Mapping[str, object]
    answer: Mapping[str, object] | None
    # The node of the review that put the question to the user.
    asked_at: NodeId
    run_id: str
    decided_at: datetime
    # True when a later answer of the project has the same question key.
    superseded: bool


class DecisionLedger(Protocol):
    """The answers of the user to the questions of the agents, read in the transaction of the
    walk, so that no agent asks again what the user already decided."""

    def entries_of_project(self, run_id: str) -> list[DecisionLedgerEntry]:
        """The answers to the questions of the agents in every run of the project of the run, the
        newest first."""
        ...


@dataclass(frozen=True)
class SummaryScope:
    """The conversation that a summary covers: its kind, its id (the transcript of an interview,
    or the run whose recaps a role reads), and the role that reads the recaps, only for those."""

    kind: MemoryScopeKind
    scope_id: str
    agent_role: AgentRole | None = None


class MemorySummaries(Protocol):
    """The summaries of the conversations that the steps read, in the transaction of the walk. A
    summary that a step makes is handed in with its result and saved with it."""

    def latest_summary(self, scope: SummaryScope) -> MemorySummaryRecord | None:
        """The summary of the conversation that covers its newest parts; None when there is
        none."""
        ...


class RunModelClients(Protocol):
    """The models that one run calls. Every call of a client counts for the run: the limits of the
    run are checked before it, and its usage is added to the step in progress after it."""

    def client_of(self, agent: AgentRole) -> ModelClient:
        """The model of an agent: the one the run chose for its role, or the default of the
        role."""
        ...

    def client_of_model(self, model_id: ModelId | None) -> ModelClient:
        """A model by its `provider:model` id; the default model when the id is None."""
        ...


# Why a model may not be chosen for an agent role: it is not a model that may be chosen, or it is
# not allowed for that role. Empty when it may.
type RoleModelProblems = Callable[[AgentRole, ModelId], list[str]]
