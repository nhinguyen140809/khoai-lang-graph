"""The content schemas of the artifact kinds and the item kinds of a workflow definition, with
the allowed values of each field that names a value list filled in."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

from khoailanggraph.domain.registry import schema_dict, schema_dict_at
from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.application.ports import WorkflowDocuments

# The value lists of a definition: the value entries of each list, by the name of the list.
type ValueLists = Mapping[str, Sequence[Mapping[str, object]]]


def _with_value_lists(
    kind: str, value_lists: ValueLists, version: int | None = None
) -> dict[str, Any]:
    """The content schema of a kind (at `version`, else the current one), with the allowed values
    of every field that names a value list filled in from the definition."""
    source = schema_dict(kind) if version is None else schema_dict_at(kind, version)
    output = json.loads(json.dumps(dict(source or {})))
    for field_schema in output.get("properties", {}).values():
        if isinstance(field_schema, dict) and "x-value-list" in field_schema:  # noqa: PLR2004 - older than the rule
            name = str(field_schema["x-value-list"])
            entry = value_lists.get(name)
            if not entry:
                continue
            keys = [str(v.get("key")) for v in entry]
            types = field_schema.get("type")
            nullable = isinstance(types, list) and "null" in types  # noqa: PLR2004 - older than the rule
            if keys:
                field_schema["enum"] = [*keys, None] if nullable else keys
            meanings = "; ".join(f"{v.get('key')}: {v.get('description', '')}" for v in entry)
            if meanings:
                field_schema["description"] = (
                    f"{str(field_schema.get('description', '')).strip()} Values: {meanings}"
                )
    return cast("dict[str, Any]", output)


def artifact_kinds_response(workflow_documents: WorkflowDocuments) -> dict[str, Any]:
    """The artifact-kinds of the definition, the shape mocks serve (§5)."""
    rules = workflow_documents.rules()
    value_lists = rules.value_lists
    item_versions = {
        str(kind): _schema_version(entry) for kind, entry in workflow_documents.item_kinds().items()
    }
    artifact_kinds: list[dict[str, Any]] = []
    for artifact in rules.artifact_kinds.values():
        item_kinds = []
        for item_kind in _listed(artifact.get("item_kinds")):
            item_kinds.append(  # noqa: PERF401 - older than the rule
                {
                    "kind": str(item_kind),
                    "schema_version": item_versions[str(item_kind)],
                    "schema": _with_value_lists(str(item_kind), value_lists),
                }
            )
        artifact_kinds.append(
            {
                "kind": str(artifact.get("kind")),
                "schema_version": _schema_version(artifact),
                "schema": _with_value_lists(str(artifact.get("kind")), value_lists),
                "item_kinds": item_kinds,
            }
        )
    return {
        "workflow_version": workflow_documents.version,
        "artifact_kinds": artifact_kinds,
    }


def content_schema_at(
    workflow_documents: WorkflowDocuments, kind: str, version: int
) -> dict[str, Any]:
    """The content schema of an artifact kind or an item kind at one version, as the client
    shows what was stored with it; 404 when the kind or the version does not exist."""
    if schema_dict_at(kind, version) is None:
        raise not_found(messages.SCHEMA_NOT_FOUND)
    return _with_value_lists(kind, workflow_documents.rules().value_lists, version)


def _schema_version(kind_entry: Mapping[str, object]) -> int:
    """The version of the content schema that a kind of the definition names; 1 when it names
    none."""
    version = kind_entry.get("schema_version", 1)
    return version if isinstance(version, int) else int(str(version))


def _listed(value: object) -> list[object]:
    """A list of the definition; empty when it is missing."""
    return list(value) if isinstance(value, list) else []
