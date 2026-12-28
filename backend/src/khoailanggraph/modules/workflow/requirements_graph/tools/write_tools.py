"""The tools with which an agent writes the items of its document, with their links, and hands in
its work.

A call writes several items of one kind, each with its links or not at all: a link to a key that
no item has, a quote that is not word for word in what it quotes, or any other rule of the entries
that an item breaks leaves that item out, and comes back to the model as the error of the call with
the position of the item, so that it corrects and sends only that one again. The other items of the
call are written. An item may link to the ref of an item written before it in the same call.
"""

from __future__ import annotations

import types
from dataclasses import dataclass, replace
from types import GenericAlias
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.artifacts.domain.errors import IntegrityError
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.modules.artifacts.domain.rules import link_rules
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    titles_of_keys,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    without_superseded,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import key_of, quotes_of
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    EvidencedBy,
    ItemLink,
    MessageLink,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.loop_words import STEP_LOOP_WORDS
from khoailanggraph.shared.agents.closed_fields import open_values
from khoailanggraph.shared.agents.middleware.narration import LoopNote, LoopNoteKind
from khoailanggraph.shared.agents.tools import (
    AgentTool,
    ToolError,
    ToolErrorCode,
    read_tool,
    write_tool,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from pydantic.fields import FieldInfo

    from khoailanggraph.modules.artifacts.domain.kinds.links import LinkTypeRules, QuoteSide
    from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import Known
    from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
    from khoailanggraph.modules.workflow.requirements_graph.step.state import ItemRef
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import (
        DraftKind,
        LinkReference,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType

# The names of the tools that are not one per kind of item, as the definition names them.
CHANGE_REVIEW = "change_review"
CHANGE_SUPERSEDE = "change_supersede"
STEP_SUBMIT = "step_submit"

LINK_TARGET_NOT_FOUND = load_text(GRAPH_PACKAGE, "_link_target_not_found", 1)
LINK_REFUSED = load_text(GRAPH_PACKAGE, "_link_refused", 1)
ITEMS_WRITTEN = load_text(GRAPH_PACKAGE, "_items_written", 1)
ITEM_NOT_WRITTEN = load_text(GRAPH_PACKAGE, "_item_not_written", 1)
ITEMS_SUPERSEDED = load_text(GRAPH_PACKAGE, "_items_superseded", 1)
KEYS_NOT_IN_DOCUMENT = load_text(GRAPH_PACKAGE, "_keys_not_in_document", 1)
KINDS_MISSING = load_text(GRAPH_PACKAGE, "_kinds_missing", 1)
HANDED_IN = load_text(GRAPH_PACKAGE, "_handed_in", 1)


def references_of(value: object) -> list[LinkReference]:
    """The links that a field of a draft asks for: none, one, or a list of them."""
    values: list[object] = value if isinstance(value, list) else [] if value is None else [value]
    references: list[LinkReference] = []
    for item in values:
        if isinstance(item, EvidencedBy):
            references.append(item.as_link())
        elif isinstance(item, str | ItemLink | MessageLink):
            references.append(item)
        else:
            msg = f"a link field holds {type(item).__name__}"
            raise TypeError(msg)
    return references


@dataclass
class DocumentWrites:
    """What the write tools of one step write into: the changes and the entries of the step, the
    document that its drafts are written into, and every key and ref that the step knows."""

    step: StepContext
    artifact_id: str
    drafts: DraftWriter
    known: Known
    link_types: Mapping[LinkType, LinkTypeRules]

    def current_items(self) -> dict[str, str]:
        """The id of each current item of the document, by key."""
        items = without_superseded(self.step.entries.read_items(self.artifact_id))
        return {item["key"]: item["item_id"] for item in items}

    def titles_of(self, keys: Sequence[str]) -> list[str]:
        """What the current items of `keys` are called, in the order of the keys."""
        items = without_superseded(self.step.entries.read_items(self.artifact_id))
        return titles_of_keys(items, keys)

    def missing_kinds(self, required: Sequence[ItemKind]) -> list[ItemKind]:
        """The kinds of `required` that no current item of the document has."""
        items = without_superseded(self.step.entries.read_items(self.artifact_id))
        present = {item["kind"] for item in items}
        return [kind for kind in required if kind not in present]

    def write_all(
        self, spec: DraftKind, drafts: Sequence[ItemDraft]
    ) -> tuple[list[tuple[ItemDraft, ItemRef]], list[ToolError]]:
        """The items of the drafts with their links, in order, each written whole or not at all:
        those written, and the error of each that was not, which names its position."""
        drafts = spec.revised(drafts)
        written: list[tuple[ItemDraft, ItemRef]] = []
        refused: list[ToolError] = []
        for position, draft in enumerate(drafts, start=1):
            known_before = dict(self.known)
            try:
                with self.step.changes.all_or_nothing():
                    prepared = spec.prepared(draft)
                    written.append((prepared, self._write(spec, prepared)))
            except ToolError as error:
                self.known.clear()
                self.known.update(known_before)
                words = {"position": str(position), "ref": draft.ref, "problem": error.message}
                refused.append(ToolError(error.code, fill(ITEM_NOT_WRITTEN, words), error.hint))
        self.tell(spec.tool_name, [_draft_title(spec, draft, item) for draft, item in written])
        return written, refused

    def tell(self, tool: str, subjects: Sequence[str]) -> None:
        """Tell the user what a call of `tool` changed: a note for each subject, such as the title
        of an item that it wrote. A write tells this itself, since a call that refuses some of its
        items still writes the others."""
        notes = [LoopNote(LoopNoteKind.TOOL, text, tool).as_json() for text in subjects if text]
        if notes:
            self.step.add_notes(notes)

    def _write(self, spec: DraftKind, draft: ItemDraft) -> ItemRef:
        try:
            item = self.drafts.write(
                spec.kind,
                spec.content_of(draft) | self._kept_values(spec, draft),
                ref=draft.ref,
                supersedes=draft.supersedes,
            )
            for link_field, link_type in spec.links.items():
                for reference in references_of(getattr(draft, link_field)):
                    self._link(item["item_id"], link_type, reference)
            for link_type, reference in () if spec.step_links is None else spec.step_links(draft):
                self._link(item["item_id"], link_type, reference)
        except IntegrityError as error:
            problems = "; ".join(violation.message for violation in error.violations)
            raise ToolError(
                ToolErrorCode.RULE_VIOLATION, fill(LINK_REFUSED, {"problems": problems})
            ) from error
        return item

    def _kept_values(self, spec: DraftKind, draft: ItemDraft) -> dict[str, object]:
        """The values of the kept fields of the kind: those of the item that the draft writes
        again, else those of a new item."""
        if not spec.kept_fields:
            return {}
        title = getattr(draft, "title", None)
        existing = self.drafts.written_again(spec.kind, draft.ref, title, draft.supersedes)
        if existing is None:
            return dict(spec.kept_fields)
        content = existing["content"]
        return {name: content.get(name, value) for name, value in spec.kept_fields.items()}

    def _link(self, source_id: str, link_type: LinkType, reference: LinkReference) -> None:
        key = key_of(reference)
        target = self.known.get(key)
        if target is None:
            words = {"key": key, "link_type": link_type}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(LINK_TARGET_NOT_FOUND, words))
        source_quote, target_quote = quotes_of(reference)
        self._check_quote("source", source_quote, link_type, source_id)
        self._check_quote("target", target_quote, link_type, target["item_id"])
        self.step.changes.add_link(
            source_id=source_id,
            target_id=target["item_id"],
            link_type=link_type,
            source_quote=source_quote,
            target_quote=target_quote,
        )

    def _check_quote(
        self, side: QuoteSide, quote: str | None, link_type: LinkType, item_id: str
    ) -> None:
        if quote is None:
            return
        item = self.step.entries.read_item(item_id)
        violations = link_rules.check_quote(
            side,
            quote,
            link_type=link_type,
            link_type_rules=self.link_types[link_type],
            kind=item["kind"],
            content=item["content"],
        )
        if violations:
            raise IntegrityError(violations)


class _DraftsArgs(BaseModel):
    items: list[ItemDraft]


def _drafts_args(
    name: str, draft: type[ItemDraft], items: FieldInfo, doc: str
) -> type[_DraftsArgs]:
    """The schema of an add tool: a list of drafts of one kind, named after the tool. It is built as
    `create_model` builds a model, since the type of the list is known only when the tool is."""
    namespace = {
        "__annotations__": {"items": GenericAlias(list, (draft,))},
        "__doc__": doc,
        "__module__": __name__,
        "items": items,
    }
    schema = types.new_class(name, (_DraftsArgs,), exec_body=lambda body: body.update(namespace))
    if not issubclass(schema, _DraftsArgs):
        msg = f"the schema {name} is not a list of drafts"
        raise TypeError(msg)
    return schema


def change_add(
    spec: DraftKind, writes: DocumentWrites, description: str, max_items: int
) -> AgentTool:
    """The tool that adds items of one kind, or writes items of the document again. Its schema is
    a list of drafts of the kind, named after the tool."""
    items_field = Field(
        min_length=1,
        max_length=max_items,
        description="The items to write, in order; an item may link to the ref of one before it.",
    )
    schema = _drafts_args(spec.tool_name, spec.draft, items_field, description)

    @write_tool(schema, counted=spec.counted)
    def run(call: _DraftsArgs) -> str:
        # A value that differs from its list only in its form is written as the list writes it.
        not_allowed = [
            replace(value.issue, path=f"items[{index}].{value.issue.path}")
            for index, draft in enumerate(call.items)
            for value in open_values(draft, spec.closed_fields)
        ]
        if not_allowed:
            raise ToolError(ToolErrorCode.INVALID_ARGUMENT, STEP_LOOP_WORDS.refused(not_allowed))
        written, refused = writes.write_all(spec, call.items)
        lines = (
            [
                fill(
                    ITEMS_WRITTEN,
                    {
                        "kind": spec.kind,
                        "written": ", ".join(
                            f"{draft.ref} as {item['key']}" for draft, item in written
                        ),
                    },
                )
            ]
            if written
            else []
        )
        if refused:
            lines += [error.message for error in refused]
            raise ToolError(refused[0].code, "\n".join(lines), refused[0].hint)
        return "\n".join(lines)

    return run


class _KeysArgs(BaseModel):
    keys: Annotated[list[str], Field(min_length=1, description="The keys of the items to drop.")]


def change_supersede(writes: DocumentWrites, description: str) -> AgentTool:
    """The tool that drops items of the document that nothing takes the place of."""

    @write_tool(create_model(CHANGE_SUPERSEDE, __base__=_KeysArgs, __doc__=description))
    def run(call: _KeysArgs) -> str:
        items = writes.current_items()
        missing = [key for key in call.keys if key not in items]
        if missing:
            words = {"keys": ", ".join(missing)}
            raise ToolError(ToolErrorCode.NOT_FOUND, fill(KEYS_NOT_IN_DOCUMENT, words))
        titles = writes.titles_of(call.keys)
        with writes.step.changes.all_or_nothing():
            for key in dict.fromkeys(call.keys):
                writes.step.changes.drop_item(items[key])
        writes.tell(CHANGE_SUPERSEDE, titles)
        return fill(ITEMS_SUPERSEDED, {"keys": ", ".join(call.keys)})

    return run


def change_review(writes: DocumentWrites, description: str) -> AgentTool:
    """The tool that lists what the step has written so far, the writes of its turn before it
    included."""

    @read_tool(create_model(CHANGE_REVIEW, __doc__=description))
    def run(_: BaseModel) -> str:
        summary = writes.step.changes.summary()
        return "\n".join(
            [
                f"added: {', '.join(summary.added) or '-'}",
                f"changed: {', '.join(summary.changed) or '-'}",
                f"dropped: {', '.join((*summary.superseded, *summary.deleted)) or '-'}",
                f"links added: {summary.links_added}",
            ]
        )

    return run


def step_submit(
    submission: type[BaseModel],
    description: str,
    writes: DocumentWrites | None,
    required: Sequence[ItemKind],
) -> AgentTool:
    """The tool with which the agent hands in its work; the loop ends when it is taken. A hand-in
    is refused while the document has no current item of a kind of `required`."""

    @write_tool(create_model(STEP_SUBMIT, __base__=submission, __doc__=description), ends_loop=True)
    def run(_: BaseModel) -> str:
        missing = [] if writes is None else writes.missing_kinds(required)
        if missing:
            words = {"kinds": ", ".join(missing)}
            raise ToolError(ToolErrorCode.RULE_VIOLATION, fill(KINDS_MISSING, words))
        return HANDED_IN

    return run


def _draft_title(spec: DraftKind, draft: ItemDraft, item: ItemRef) -> str:
    """What the item of a draft is called: the title field of its kind in the draft, else the key
    of the item."""
    field = layout_of(spec.kind).title_field
    title = None if field is None else getattr(draft, field, None)
    return title if isinstance(title, str) and title.strip() else item["key"]
