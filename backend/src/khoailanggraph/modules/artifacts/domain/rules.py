"""Integrity rules over artifact and item content (docs/DATA_SHAPE §8).

Every check is a pure function of the data it needs; the caller (the artifact
feature, the workflow, a test) reads the data a check requires and passes it
in — the domain itself does no I/O. Content failures are returned as
`Violation` rows; a save path collects them and raises one `IntegrityError`
when the write must be rejected.

The definition parts a check needs are passed in already keyed by name
(`value_lists[name] = [entry, ...]`, `artifact_kinds[kind] = {...}`,
`link_types[type] = {...}`); the agents package maps the raw lists of a
definition file onto these mappings.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import TYPE_CHECKING, Any, TypedDict

from jsonschema import Draft202012Validator

from khoailanggraph.modules.artifacts.domain.content.registry import (
    all_item_kinds,
    schema_dict,
    schema_dict_at,
)
from khoailanggraph.modules.artifacts.domain.content.schema_keys import VALUE_LIST_KEY, WIDGET_KEY
from khoailanggraph.modules.artifacts.domain.errors import RuleName, Violation
from khoailanggraph.modules.artifacts.domain.links import (
    SECTION_KIND,
    SUPERSEDES,
    allowed_target_kinds,
)
from khoailanggraph.shared.text import collapse_whitespace

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.modules.artifacts.domain.links import LinkTypeRules, QuoteSide
    from khoailanggraph.modules.artifacts.domain.listed_key import ListedKey
    from khoailanggraph.shared.types.aggregate_ids import ItemId
    from khoailanggraph.shared.types.workflow_kinds import (
        ArtifactKind,
        EntryKind,
        ItemKind,
        LinkType,
    )

MAX_SECTION_DEPTH = 4


class ListedValue(TypedDict):
    """One value of a named value list of the workflow definition."""

    key: ListedKey
    title: str
    description: str


class ArtifactKindRules(TypedDict):
    """What the rules read of an artifact kind of the workflow definition. `per_project` is a
    `PerProject` value."""

    per_project: str
    subject_item_kind: ItemKind | None
    item_kinds: list[ItemKind]


def schema_with_value_lists(
    kind: EntryKind,
    value_lists: Mapping[str, Sequence[ListedValue]],
    version: int | None = None,
) -> dict[str, Any]:
    """A kind's content schema (at `version`, else the canonical one; empty when that version does
    not exist) with every `x-value-list` field given its enum.

    Mirrors what the client sees: the keys of the named value list of the
    definition in use become the field's enum (null appended when the field is
    nullable), and each value's description joins the field description.
    """
    source = schema_dict(kind) if version is None else schema_dict_at(kind, version)
    schema = copy.deepcopy(dict(source or {}))
    for _field, spec in schema.get("properties", {}).items():  # noqa: PERF102 - older than the rule
        if not isinstance(spec, dict) or VALUE_LIST_KEY not in spec:
            continue
        entries = list(value_lists.get(str(spec[VALUE_LIST_KEY]), []))
        keys = [entry["key"] for entry in entries]
        types = spec.get("type")
        nullable = isinstance(types, list) and "null" in types  # noqa: PLR2004 - older than the rule
        if keys:
            spec["enum"] = [*keys, None] if nullable else keys
        meanings = "; ".join(f"{entry['key']}: {entry['description']}" for entry in entries)
        if meanings:
            spec["description"] = f"{str(spec.get('description', '')).strip()} Values: {meanings}"
    return schema


def validate_content(
    kind: EntryKind,
    content: Mapping[str, object],
    *,
    value_lists: Mapping[str, Sequence[ListedValue]],
    plan_values: Mapping[str, Sequence[str]] | None = None,
) -> list[Violation]:
    """Check one artifact's or item's content against its canonical schema.

    `value_lists` holds the named lists of the definition version in use, keyed
    by name: fields marked `x-value-list` accept the keys of their list (and
    null when the field is nullable). `plan_values` maps an `x-value-from`
    reference (e.g. `elicitation_plan.topics`) to the values the referenced
    artifact currently holds; every value of such a field, and every element
    when it is a list, must come from that list (null allowed when nullable; a
    reference with no artifact yet accepts only null).
    """
    schema = schema_with_value_lists(kind, value_lists)
    validator = Draft202012Validator(schema)
    violations = [
        Violation(
            RuleName.CONTENT,
            error.message,
            path=".".join(str(part) for part in error.absolute_path),
        )
        for error in sorted(
            validator.iter_errors(dict(content)),
            key=lambda error: list(error.absolute_path),
        )
    ]
    if plan_values is not None:
        violations.extend(check_plan_values(kind, content, plan_values))
    violations.extend(_check_assumption_plan(kind, content))
    return violations


# An assumption that the design rests on has to say how it can be confirmed, or nobody will.
ASSUMPTION_PLAN_MIN_IMPACT = 4


def _check_assumption_plan(kind: EntryKind, content: Mapping[str, object]) -> list[Violation]:
    """An assumption at impact 4 or 5 names how it is confirmed.

    The JSON Schema cannot express it, and an assumption that high without a plan is one the
    project will never check: the statement alone looks like a decision that was made.
    """
    if kind != "assumption":  # noqa: PLR2004 - older than the rule
        return []
    impact = content.get("impact")
    plan = str(content.get("validation_plan") or "").strip()
    if isinstance(impact, int) and impact >= ASSUMPTION_PLAN_MIN_IMPACT and not plan:
        return [
            Violation(
                RuleName.ASSUMPTION_PLAN,
                "an assumption at impact 4 or 5 says how it can be confirmed",
                path="validation_plan",
            )
        ]
    return []


def value_references(kind: ArtifactKind | ItemKind) -> list[str]:
    """The `x-value-from` references of a kind: where the values of its fields come from."""
    fields = schema_dict(kind).get("properties", {}).values()
    return [str(source) for field in fields if (source := field.get("x-value-from")) is not None]


def lifecycle_fields(kind: ItemKind) -> frozenset[str]:
    """The fields that say what happened to an item, and not what the item says."""
    fields = schema_dict(kind).get("properties", {}).items()
    return frozenset(name for name, field in fields if field.get("x-lifecycle"))


def check_plan_values(
    kind: EntryKind,
    content: Mapping[str, object],
    plan_values: Mapping[str, Sequence[str]],
) -> list[Violation]:
    """Check every field marked `x-value-from` against the values the
    referenced artifact currently holds."""
    violations: list[Violation] = []
    schema = dict(schema_dict(kind))
    for field, spec in schema.get("properties", {}).items():
        if not isinstance(spec, dict):
            continue
        reference = spec.get("x-value-from")
        if not isinstance(reference, str):
            continue
        allowed = list(plan_values.get(reference, []))
        value = content.get(field)
        values = value if isinstance(value, list) else [value]
        for entry in values:
            if entry is not None and entry not in allowed:
                violations.append(  # noqa: PERF401 - older than the rule
                    Violation(
                        RuleName.PLAN_VALUES,
                        f"{entry!r} is not one of {reference}",
                        path=field,
                    )
                )
    return violations


def check_item_in_artifact(
    item_kind: ItemKind,
    artifact_kind: ArtifactKind,
    artifact_kinds: Mapping[ArtifactKind, ArtifactKindRules],
) -> list[Violation]:
    """Whether an item kind lives inside an artifact kind of the definition."""
    spec = artifact_kinds.get(artifact_kind)
    if spec is not None and item_kind in spec["item_kinds"]:
        return []
    return [
        Violation(RuleName.ITEM_IN_ARTIFACT, f"{item_kind} is not an item kind of {artifact_kind}")
    ]


def check_parent(
    parent: ItemEntry | None, item_kind: ItemKind, content: Mapping[str, object]
) -> list[Violation]:
    """Whether an item may be inside its parent: a section, or an item of the same kind that the
    schema of the kind allows (`x-parent-by`), such as the epic of a user story."""
    if parent is None or parent.kind == SECTION_KIND:
        return []
    by = schema_dict(item_kind).get("x-parent-by")
    if by is not None and parent.kind == item_kind:
        needed = by["parents"].get(content.get(by["field"]))
        if needed is not None and parent.content.get(by["field"]) == needed:
            return []
    return [
        Violation(
            RuleName.PARENT_ITEM,
            f"this {item_kind} cannot be inside {parent.key}",
            path="parent_item_id",
        )
    ]


def check_item_tree(items: Sequence[ItemEntry]) -> list[Violation]:
    """Whether no item is inside itself, and no item has more than `MAX_SECTION_DEPTH` sections on
    its path from the top, itself included."""
    by_id = {item.id: item for item in items}

    def parent_of(child: ItemEntry) -> ItemEntry | None:
        return None if child.parent_id is None else by_id.get(child.parent_id)

    violations: list[Violation] = []
    for item in items:
        path = [item]
        while (parent := parent_of(path[-1])) is not None and parent not in path:
            path.append(parent)
        if parent is item:
            problem = f"{item.key} would be inside itself"
        elif sum(entry.kind == SECTION_KIND for entry in path) > MAX_SECTION_DEPTH:
            problem = f"{item.key} would be inside more than {MAX_SECTION_DEPTH} levels of sections"
        else:
            continue
        violations.append(Violation(RuleName.TREE, problem, path="parent_item_id"))
    return violations


@dataclasses.dataclass(frozen=True, slots=True)
class LinkCandidate:
    """One link a save path wants to write, before the rules accept it."""

    link_type: LinkType
    source_id: ItemId
    source_kind: ItemKind
    target_id: ItemId
    target_kind: ItemKind


def _section_link_problem(link: LinkCandidate) -> str:
    """Why a link with a section is refused, and for a `supersedes` link what to do instead."""
    if link.link_type != SUPERSEDES:
        return "a section is never linked"
    fields = " or ".join(sorted(lifecycle_fields(SECTION_KIND)))
    return f"a section is never superseded: change its {fields} in place instead"


def check_link(
    link: LinkCandidate,
    *,
    link_types: Mapping[LinkType, LinkTypeRules],
) -> list[Violation]:
    """The per-link rules: no section endpoints, no self link, allowed pair."""
    violations: list[Violation] = []
    if SECTION_KIND in {link.source_kind, link.target_kind}:
        violations.append(Violation(RuleName.LINK_ENDPOINTS, _section_link_problem(link)))
    if link.source_id == link.target_id:
        violations.append(Violation(RuleName.NO_SELF_LINK, str(link.source_id)))
    if link.target_kind not in allowed_target_kinds(
        link.link_type, link.source_kind, link_types, all_item_kinds()
    ):
        violations.append(
            Violation(
                RuleName.LINK_TYPE,
                f"{link.source_kind} -> {link.target_kind} is not a pair of {link.link_type}",
            )
        )
    return violations


# A quote is one run of words of at most this many characters.
MAX_QUOTE_LENGTH = 300
_QUOTABLE_WIDGETS = frozenset({"text", "textarea"})


def quotable_texts(kind: ItemKind, content: Mapping[str, object]) -> list[str]:
    """The text of the `text` and `textarea` fields of an item: where a quote may be found."""
    fields = schema_dict(kind)["properties"]
    return [
        value
        for name, field in fields.items()
        if field.get(WIDGET_KEY) in _QUOTABLE_WIDGETS
        and isinstance(value := content.get(name), str)
    ]


def check_quote(  # noqa: PLR0913 - a side, its words, and the link type and item they belong to
    side: QuoteSide,
    quote: str,
    *,
    link_type: LinkType,
    link_type_rules: LinkTypeRules | None,
    kind: ItemKind,
    content: Mapping[str, object],
) -> list[Violation]:
    """The quote rules of one side of a link: the link type allows a quote on that side (a type
    that the definition does not have allows none), the quote
    is not empty and has at most 300 characters, and it is found word for word in one `text` or
    `textarea` field of the item it quotes, where a space and a line break count the same."""
    allowed = link_type_rules is not None and link_type_rules["quotes"][side]
    if not allowed:
        return [Violation(RuleName.QUOTE, f"{link_type} does not allow a quote of the {side}")]
    if not quote.strip():
        return [Violation(RuleName.QUOTE, f"the {side} quote of {link_type} is empty")]
    if len(quote) > MAX_QUOTE_LENGTH:
        return [
            Violation(RuleName.QUOTE, f"the {side} quote of {link_type} is over {MAX_QUOTE_LENGTH}")
        ]
    words = collapse_whitespace(quote)
    if not any(words in collapse_whitespace(text) for text in quotable_texts(kind, content)):
        return [
            Violation(
                RuleName.QUOTE,
                f"the {side} quote of {link_type} is not found word for word in the {kind}",
            )
        ]
    return []
