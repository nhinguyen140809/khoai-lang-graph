"""How a step writes the drafts of one kind of item with tools: the schema of a draft, its links,
its closed fields and what the step makes of them before it writes them, and the name of the
tool that adds them."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from khoailanggraph.shared.agents.closed_fields import NoneFits

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
        ItemLink,
        MessageLink,
    )
    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType

# The name of the tool that adds items of a kind is this prefix and the kind.
CHANGE_ADD_PREFIX = "change_add_"

# A change that a step makes to the drafts of one call before it writes them, such as a second
# opinion on the values of some of their fields, asked for all of them at once.
type DraftRevision = Callable[[Sequence[ItemDraft]], Sequence[ItemDraft]]

# What the step makes of one draft before it writes it, such as a quote written as its document
# writes it. It raises `ToolError` to refuse that draft alone, while the other drafts of the call
# are still written.
type DraftPreparation = Callable[[ItemDraft], ItemDraft]

# What a link names: the key or the ref of an item, an item with the words it quotes, or a message
# of an interview with the words it quotes.
type LinkReference = str | ItemLink | MessageLink

# The links that the step gives the item of a draft whatever the draft says, such as the link of
# an observation to the document it was mined from, each with its link type.
type StepLinksOf = Callable[[ItemDraft], Sequence[tuple[LinkType, LinkReference]]]

# The content of the item of a draft, for a kind whose item holds more than its draft says, such
# as a value that the step sets or a field kept from the draft that is also a link.
type ItemContentOf = Callable[[ItemDraft], dict[str, object]]


@dataclass(frozen=True)
class DraftKind:
    """How a draft of one kind of item is written: its schema, the link type of each of its fields
    that names other items, and its fields that take only the values of a list, with their paths
    inside the draft."""

    kind: ItemKind
    draft: type[ItemDraft]
    links: Mapping[str, LinkType]
    closed_fields: Sequence[ClosedField] = ()
    revision: DraftRevision | None = None
    preparation: DraftPreparation | None = None
    # The fields of the content that the step sets, not the draft: an item that a draft writes
    # again keeps their values, and a new item gets the value given here.
    kept_fields: Mapping[str, object] = field(default_factory=dict)
    item_content: ItemContentOf | None = None
    step_links: StepLinksOf | None = None
    # The name of the tool that adds the items, for a kind whose tool does not follow the name of
    # the kind, such as the tool that keeps pages of a search as documents of the corpus.
    named_tool: str | None = None
    # Whether a call of its tool counts toward the calls of the loop. The pages that the searches
    # found are kept outside that budget, so that a step whose searches are spent can still keep
    # them and hand in.
    counted: bool = True

    def revised(self, drafts: Sequence[ItemDraft]) -> Sequence[ItemDraft]:
        """The drafts as the step writes them, after the revision of their kind, if it has one."""
        return drafts if self.revision is None else self.revision(drafts)

    def prepared(self, draft: ItemDraft) -> ItemDraft:
        """One draft as the step writes it, after the preparation of its kind, if it has one."""
        return draft if self.preparation is None else self.preparation(draft)

    @property
    def tool_name(self) -> str:
        """The name of the tool that adds items of the kind."""
        return self.named_tool or f"{CHANGE_ADD_PREFIX}{self.kind}"

    def content_of(self, draft: ItemDraft) -> dict[str, object]:
        """The content of the item: what the kind builds from the draft when it builds it, else the
        draft without the fields that are links or say what it replaces."""
        if self.item_content is not None:
            return self.item_content(draft)
        return draft.model_dump(mode="json", exclude={"ref", "supersedes", *self.links})


# What separates the names of a path through an answer, as a closed field writes it.
_PATH_STEP = "."


def drafts_with_fields(
    drafts_by_list: Mapping[str, DraftKind], fields: Sequence[ClosedField]
) -> tuple[DraftKind, ...]:
    """Each kind of draft with the closed fields of the whole output of its role that lie under
    the list of the output that holds its drafts, with their paths inside one draft. The closed
    fields of a role are written for the output that holds every item at once; a loop checks
    each draft of a call on its own."""
    return tuple(
        replace(
            spec,
            closed_fields=tuple(
                _one_draft(closed, output_list)
                for closed in fields
                if closed.path.startswith(f"{output_list}{_PATH_STEP}")
            ),
        )
        for output_list, spec in drafts_by_list.items()
    )


def _one_draft(closed: ClosedField, output_list: str) -> ClosedField:
    """A closed field of the whole output as a field of one draft. A field whose entry is left out
    when no value fits is, for the draft itself, a value to choose: a loop leaves a draft out by
    not writing it."""
    path = closed.path.removeprefix(f"{output_list}{_PATH_STEP}")
    drops_the_draft = closed.none_fits is NoneFits.DROP_ENTRY and _PATH_STEP not in path
    return replace(
        closed, path=path, none_fits=NoneFits.REFUSE if drops_the_draft else closed.none_fits
    )


def drafts_by_tool(kinds: Sequence[DraftKind]) -> dict[str, DraftKind]:
    """The kinds of draft by the name of the tool that adds them."""
    return {spec.tool_name: spec for spec in kinds}
