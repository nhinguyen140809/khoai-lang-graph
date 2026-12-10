"""The ports the graph needs from the world outside it (ports.py of the docs).

`ArtifactSink` and `DirectiveSink` are Protocols: the graph declares what it
needs and never imports a feature. The product wires the database-backed
implementations of the artifacts feature at run start; the research harness
and the tests wire in-memory ones. The same domain rules govern both, so what
an agent produces and what the API validates cannot disagree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NotRequired, Protocol, TypedDict, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, ItemRef
    from khoailanggraph.llm.usage import Usage


class RunLimitError(Exception):
    """A limit of the run or of the user stopped the next call to a model.

    `code` is the error code the run fails with: `cost_limit_exceeded` or `budget_exceeded`.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class StaleItemError(Exception):
    """The item changed since the node read it, because another run of the project wrote it.

    A node that writes an item it read passes the version it read; the sink refuses the write when
    the stored version differs, and the node reads the item again and retries.
    """


class AnsweredChange(TypedDict):
    """Words of the user that a node carried out, with the keys of the items it changed for them."""

    request: str
    words: str
    items: list[str]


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
    # `added` for an item the user wrote, `edited` while their last edit of it stands.
    by_user: NotRequired[str]
    # A version of the item was written to carry out words of the user.
    from_answer: NotRequired[bool]
    # An assumption the user said is wrong, also when it was written again afterwards.
    corrected: NotRequired[bool]
    # The key of the item this one sits in, such as the epic of a user story.
    parent: NotRequired[str]
    # The user put it where it is, in that item or out of every one: no agent moves it.
    placed_by_user: NotRequired[bool]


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
    target_node: str
    instruction: str
    iteration: int
    item_ids: list[str]
    # What the user typed in the messages behind an `intent` directive.
    said: NotRequired[list[str]]
    # The keys of the interviewees that the message of an `intent` directive asks to be asked.
    ask: NotRequired[list[str]]


@runtime_checkable
class ArtifactSink(Protocol):
    """Everything the workflow writes into, or reads from, the artifact store.

    Implementations validate every write through `domain.rules` and reject it
    with `domain.errors.IntegrityError` when a rule fails; keys are assigned
    from the project counters and never reused; every write produces a
    revision. `ref`s are unique per node response and are resolved by
    `add_item`, so an agent never sees a generated key before it exists.

    A node announces itself with `begin_node` before it runs: the sink credits the writes of the
    node to its agent role, and `add_report` posts the report of the node as a message of the
    chat, with the artifacts and the items written since `begin_node` as its refs.
    """

    def begin_node(self, agent_role: str | None) -> None:
        """The node about to run, by its agent role (none for a node that is no agent)."""
        ...

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The short notes of the node to the user, each with a `kind` and a `text`, in the
        order written: they are kept with the step and sent to the stream as they come."""
        ...

    def add_report(self, content: str) -> None:
        """The report of the node, for the user: a message of the chat that refers to the
        artifacts and the items the node wrote."""
        ...

    def record_answers(self, answers: Sequence[AnsweredChange]) -> None:
        """Keep which words of the user led to which of the versions the node wrote, for the
        history of those items. An item that the node did not write is left out."""
        ...

    def create_artifact(
        self,
        project_id: str,
        kind: str,
        *,
        title: str,
        content: dict[str, object],
        summary: str | None = None,
        subject_id: str | None = None,
    ) -> ArtifactRef:
        """A new artifact of `kind` (one artifact for a `one-per-project` kind)."""
        ...

    def read_artifact(
        self,
        project_id: str,
        kind: str,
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

    def user_deleted(self, artifact_id: str) -> list[ItemRecord]:
        """The items of one artifact that the user deleted themselves."""
        ...

    def update_artifact_content(
        self,
        artifact_id: str,
        content: dict[str, object],
    ) -> ArtifactRef:
        """Replace writable content fields of an artifact (a new version)."""
        ...

    def add_item(
        self,
        artifact_id: str,
        kind: str,
        content: dict[str, object],
        *,
        ref: str | None = None,
        subject_id: str | None = None,
        parent_id: str | None = None,
    ) -> ItemRef:
        """A new item inside `artifact_id`; `ref` becomes its response ref."""
        ...

    def mark_item_superseded(self, item_id: str) -> ItemRef:
        """Flip an item's review status to superseded (a rework replacement)."""
        ...

    def set_parent(self, item_id: str, parent_id: str | None) -> ItemRef:
        """Put an item inside another one, such as a story in its epic, or at the top level with
        None: a new version, credited to the agent. Nothing changes when it is there already."""
        ...

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, object],
        *,
        reason: str,
        by_user: bool,
        expected_version: int | None = None,
    ) -> ItemRef:
        """Replace the content of an item after a checkpoint edit (a new version).

        `reason` is the change reason of the revision (`user_edit` for a person, `rework` for a
        node), and `by_user` decides who the rewrite is credited to. `expected_version` is the
        version the caller read: when the stored version differs, the write raises `StaleItemError`
        and the caller reads the item again.
        """
        ...

    def add_link(
        self,
        *,
        source_id: str,
        target_id: str,
        link_type: str,
        source_quote: str | None = None,
        target_quote: str | None = None,
        note: str | None = None,
    ) -> None:
        """One trace link, checked against the pairs of the definition in use."""
        ...

    def remove_link(self, *, source_id: str, target_id: str, link_type: str) -> None:
        """Take a trace link out (it stays in the history), such as a link of a story to a
        requirement that another one replaced."""
        ...

    def drop_agent_links(self, *, source_id: str, link_type: str) -> None:
        """Take out the links of `link_type` from an item that the agents wrote, before the item
        is linked again as it is written now. The links the user made stay."""
        ...

    def set_artifact_summary(self, artifact_id: str, summary: str) -> ArtifactRef:
        """The short overview shown at the top of an artifact."""
        ...

    def approve_artifact(self, artifact_id: str) -> ArtifactRef:
        """Set an artifact and its draft items to approved (approve option)."""
        ...

    def plan_values(self, project_id: str, reference: str) -> list[str]:
        """The values of the field an `x-value-from` reference names (top of the
        referenced artifact), for the plan-values integrity rule."""
        ...


class DirectiveItem(TypedDict):
    """An item a directive refers to, and what it is to the directive."""

    item_id: str
    role: str


@runtime_checkable
class DirectiveSink(Protocol):
    """Where node-issued directives are recorded, so the UI can explain loops."""

    def create_directive(
        self,
        run_id: str,
        kind: str,
        *,
        target_node: str,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
        said: Sequence[str] = (),
        ask: Sequence[str] = (),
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

    def before_call(self, role: str) -> None:
        """Raise `RunLimitError` when the cost limit of the run or the budget of the user does not
        allow another call."""
        ...

    def record_text(self, role: str, text: str) -> None:
        """A piece of the text the model is generating."""
        ...

    def record_call(self, role: str, model_id: str, usage: Usage) -> None:
        """Add the usage of one call to the step in progress and to the run."""
        ...
