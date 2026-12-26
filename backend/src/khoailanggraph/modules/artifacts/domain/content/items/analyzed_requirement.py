"""Content of an analyzed requirement item, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey

# What a requirement is: a behaviour of the system, a quality it must hold, or a limit on the
# design.


class RequirementType(StrEnum):
    """What a requirement asks for: a function, a quality of the system, or a constraint on it."""

    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    CONSTRAINT = "constraint"


class AnalyzedRequirementContent(BaseModel):
    """A requirement after analysis: merged, classified and prioritized.

    `quality_category` is set for a non-functional requirement (from the
    quality_category value list) and null otherwise; `priority` comes from the
    priority value list. What it was built from (`derived_from`) and the
    personas that want it (`involves`) are trace links.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    statement: str
    type: RequirementType
    quality_category: str | None
    priority: ListedKey
    rationale: str
