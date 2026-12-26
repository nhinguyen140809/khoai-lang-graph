"""The ids of the aggregates that other modules refer to.

A module keeps the id of an aggregate of another module, never the aggregate itself, so these ids
are the one thing the modules share about each other's aggregates. Each one is its own type, so a
thread id is never passed where a project id is expected. An id used only inside its module (a
step, an event) stays in that module.
"""

from __future__ import annotations

from typing import NewType
from uuid import UUID

UserId = NewType("UserId", UUID)
ProjectId = NewType("ProjectId", UUID)
ThreadId = NewType("ThreadId", UUID)
RunId = NewType("RunId", UUID)
ArtifactId = NewType("ArtifactId", UUID)
ItemId = NewType("ItemId", UUID)


# The ids as text, as JSON and the state of a run keep them. A text that is not a UUID raises
# `ValueError`.
def parse_user_id(text: str) -> UserId:
    """The user id that the text writes."""
    return UserId(UUID(text))


def parse_project_id(text: str) -> ProjectId:
    """The project id that the text writes."""
    return ProjectId(UUID(text))


def parse_artifact_id(text: str) -> ArtifactId:
    """The artifact id that the text writes."""
    return ArtifactId(UUID(text))


def parse_item_id(text: str) -> ItemId:
    """The item id that the text writes."""
    return ItemId(UUID(text))
