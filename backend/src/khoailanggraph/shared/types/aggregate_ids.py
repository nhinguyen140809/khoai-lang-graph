"""The ids of the aggregates that other modules refer to.

A module keeps the id of an aggregate of another module, never the aggregate itself, so these ids
are the one thing the modules share about each other's aggregates. Each one is its own type, so a
thread id is never passed where a project id is expected. An id used only inside its module (a
step, an event) stays in that module.
"""

from __future__ import annotations

from typing import NewType
from uuid import UUID

ProjectId = NewType("ProjectId", UUID)
ThreadId = NewType("ThreadId", UUID)
RunId = NewType("RunId", UUID)
ArtifactId = NewType("ArtifactId", UUID)
ItemId = NewType("ItemId", UUID)
