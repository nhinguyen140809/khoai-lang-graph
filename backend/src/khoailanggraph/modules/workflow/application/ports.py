"""The ports the graph needs from the world outside it (ports.py of the docs).

`EntryReader` and `DirectiveSink` are Protocols: the graph declares what it
needs and never imports a feature. What a node writes to the artifacts goes to
the change set of its step, which the same domain rules govern as the edits
of the API, so what an agent produces and what the API validates cannot
disagree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, TypedDict, runtime_checkable

from khoailanggraph.shared.types.errors import AppError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.model_access import Usage
    from khoailanggraph.modules.workflow.domain.directive_source import DirectiveSource
    from khoailanggraph.modules.workflow.domain.node_id import NodeId
    from khoailanggraph.shared.search.contract import SearchOptions, SearchResult
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.workflow_kinds import ArtifactKind


class Search(Protocol):
    """Searches for some queries, with the options of `SearchWeb` when there are any."""

    def __call__(
        self, queries: Sequence[str], options: SearchOptions | None = None, /
    ) -> SearchResult:
        """The documents found for the queries, the best first."""
        ...


class RunLimitError(AppError):
    """A limit of the run or of the user stopped the next call to a model.

    `code` is the error code the run fails with.
    """


class LinkRecord(TypedDict):
    """One outgoing trace link of an item, in prompt-view form."""

    link_type: str
    """The keys of the linked items (or {message, quote} objects for evidence)."""
    targets: list[str]
    """Exact words on the target side for evidence links (else empty)."""
    quotes: dict[str, str]


class ItemRecord(TypedDict):
    """An item as the graph reads it: identity, content and outgoing links."""

    item_id: str
    kind: str
    key: str
    version: int
    review_status: str
    content: dict[str, object]
    links: list[LinkRecord]


class ArtifactRecord(TypedDict):
    """An artifact as the graph reads it, with its items in outline order."""

    artifact_id: str
    kind: str
    title: str
    version: int
    review_status: str
    content: dict[str, object]
    items: list[ItemRecord]


class ArtifactDirectiveRecord(TypedDict):
    """One recorded directive as a re-entering node reads it (§2.1)."""

    id: str
    kind: str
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

    def read_item(self, item_id: str) -> ItemRecord:
        """One item at its current version."""
        ...

    def read_items(self, artifact_id: str) -> list[ItemRecord]:
        """All items of one artifact, in outline order."""
        ...


class DirectiveItem(TypedDict):
    """An item a directive refers to, and what it is to the directive."""

    item_id: str
    role: str


@runtime_checkable
class DirectiveSink(Protocol):
    """Where node-issued directives are recorded, so the UI can explain loops."""

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: str,
        *,
        target_node: NodeId,
        source: DirectiveSource,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
    ) -> str:
        """Record one directive (`rework` or `intent`); returns its id."""
        ...

    def read_directive(self, directive_id: str) -> ArtifactDirectiveRecord | None:
        """One directive, for the nodes that re-enter a stage."""
        ...


@runtime_checkable
class LlmGate(Protocol):
    """The one place around every call to a model: it checks the limits before the call and
    records the usage after it."""

    def before_call(self, role: AgentRole) -> None:
        """Raise `RunLimitError` when the cost limit of the run or the budget of the user does not
        allow another call."""
        ...

    def record_text(self, role: AgentRole, text: str) -> None:
        """A piece of the text the model is generating."""
        ...

    def record_call(self, role: AgentRole, model_id: ModelId, usage: Usage) -> None:
        """Add the usage of one call to the step in progress and to the run."""
        ...


# Why a model may not be chosen for an agent role: it is not a model that may be chosen, or it is
# not allowed for that role. Empty when it may.
type RoleModelProblems = Callable[[AgentRole, ModelId], list[str]]
