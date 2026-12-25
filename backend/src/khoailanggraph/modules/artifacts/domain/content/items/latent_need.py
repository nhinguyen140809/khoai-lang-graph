"""Content of a latent need item, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class LatentNeedConfidence(StrEnum):
    """How sure the analysis is that the need is real."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class LatentNeedDisposition(StrEnum):
    """What became of a latent need: still open, promoted to a requirement, or dismissed."""

    OPEN = "open"
    PROMOTED = "promoted"
    DISMISSED = "dismissed"


class LatentNeedContent(BaseModel):
    """A need no persona stated directly, inferred from what they said.

    `disposition` records what became of it: open, promoted (a requirement
    was created from it) or dismissed. Which messages evidenced the inference
    (`evidenced_by`) and which personas it involves are trace links.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    reasoning: str
    confidence: LatentNeedConfidence
    disposition: LatentNeedDisposition
