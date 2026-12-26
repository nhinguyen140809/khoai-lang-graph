"""The content schemas of the artifact kinds and the item kinds of a workflow definition, with
the allowed values of each field that names a value list filled in."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.modules.artifacts.domain.content.registry import kind_named, schema_dict_at
from khoailanggraph.modules.artifacts.domain.content_rules import schema_with_value_lists
from khoailanggraph.shared.types.errors import not_found
from khoailanggraph.shared.types.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.application.ports import WorkflowDocuments

# The value lists of a definition: the value entries of each list, by the name of the list.
type ValueLists = Mapping[str, Sequence[Mapping[str, object]]]


def artifact_kinds_response(workflow_documents: WorkflowDocuments) -> dict[str, object]:
    """The artifact-kinds of the definition, the shape mocks serve (§5)."""
    rules = workflow_documents.rules()
    value_lists = rules.value_lists
    item_versions = {
        kind: _schema_version(entry) for kind, entry in workflow_documents.item_kinds().items()
    }
    artifact_kinds: list[dict[str, object]] = []
    for artifact_kind, artifact in rules.artifact_kinds.items():
        item_kinds = [
            {
                "kind": item_kind,
                "schema_version": item_versions[item_kind],
                "schema": schema_with_value_lists(item_kind, value_lists),
            }
            for item_kind in (ItemKind(str(kind)) for kind in _listed(artifact.get("item_kinds")))
        ]
        artifact_kinds.append(
            {
                "kind": artifact_kind,
                "schema_version": _schema_version(artifact),
                "schema": schema_with_value_lists(artifact_kind, value_lists),
                "item_kinds": item_kinds,
            }
        )
    return {
        "workflow_version": workflow_documents.version,
        "artifact_kinds": artifact_kinds,
    }


def content_schema_at(
    workflow_documents: WorkflowDocuments, kind_name: str, version: int
) -> dict[str, object]:
    """The content schema of an artifact kind or an item kind at one version, as the client
    shows what was stored with it; 404 when the kind or the version does not exist."""
    kind = kind_named(kind_name)
    if kind is None or schema_dict_at(kind, version) is None:
        raise not_found(messages.SCHEMA_NOT_FOUND)
    return schema_with_value_lists(kind, workflow_documents.rules().value_lists, version)


def _schema_version(kind_entry: Mapping[str, object]) -> int:
    """The version of the content schema that a kind of the definition names; 1 when it names
    none."""
    version = kind_entry.get("schema_version", 1)
    return version if isinstance(version, int) else int(str(version))


def _listed(value: object) -> list[object]:
    """A list of the definition; empty when it is missing."""
    return list(value) if isinstance(value, list) else []
