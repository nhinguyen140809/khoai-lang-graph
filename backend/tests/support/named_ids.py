"""Ids that a test gives by name: an item by its key, an artifact by its kind, a project by a
label. The same name always gives the same id, so a test can name an entry again without keeping
it."""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId, RunId


def project_id_of(name: str) -> ProjectId:
    """The id of the project that the test calls `name`."""
    return ProjectId(uuid5(NAMESPACE_URL, f"project/{name}"))


def artifact_id_of(name: str) -> ArtifactId:
    """The id of the artifact that the test calls `name`."""
    return ArtifactId(uuid5(NAMESPACE_URL, f"artifact/{name}"))


def run_id_of(name: str) -> RunId:
    """The id of the run that the test calls `name`."""
    return RunId(uuid5(NAMESPACE_URL, f"run/{name}"))


def item_id_of(key: str) -> ItemId:
    """The id of the item that the test calls `key`."""
    return ItemId(uuid5(NAMESPACE_URL, f"item/{key}"))


# The project of the runs that the tests walk, as the state of a run keeps it.
RUN_PROJECT_ID = str(project_id_of("project-1"))
