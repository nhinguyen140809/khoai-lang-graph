"""The reference to an artifact that a review keeps in its row and shows in the API."""

from __future__ import annotations

from pydantic import BaseModel

from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


class ArtifactRef(BaseModel):  # noqa: D101 - its docstring would become the description in the API
    artifact_id: str
    kind: ArtifactKind
    title: str
    version: int
