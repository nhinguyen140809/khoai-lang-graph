"""The rules of the content of an artifact or an item: its schema, with the value lists of the
definition in use, the values that another artifact offers, and the checks that a schema cannot
express.

Every check is a pure function of the data it needs: the caller reads that data and passes it in,
and the domain does no I/O. A failure is returned as a `Violation`; a save path collects them and
raises one `IntegrityError` when the write must be rejected. The parts of the definition that a
check needs come in keyed by name (`value_lists[name] = [entry, ...]`).
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, TypedDict

from jsonschema import Draft202012Validator

from khoailanggraph.modules.artifacts.domain.content.registry import (
    schema_dict,
    schema_dict_at,
)
from khoailanggraph.modules.artifacts.domain.content.schema_keys import (
    VALUE_FROM_KEY,
    VALUE_LIST_KEY,
)
from khoailanggraph.modules.artifacts.domain.errors import RuleName, Violation

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
    from khoailanggraph.shared.kernel.workflow_kinds import (
        ArtifactKind,
        EntryKind,
        ItemKind,
    )
    from khoailanggraph.shared.types.open_types import JsonSchema


class ListedValue(TypedDict):
    """One value of a named value list of the workflow definition."""

    key: ListedKey
    title: str
    description: str


def schema_with_value_lists(
    kind: EntryKind,
    value_lists: Mapping[str, Sequence[ListedValue]],
    version: int | None = None,
) -> JsonSchema:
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
    return [str(source) for field in fields if (source := field.get(VALUE_FROM_KEY)) is not None]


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
        reference = spec.get(VALUE_FROM_KEY)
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
