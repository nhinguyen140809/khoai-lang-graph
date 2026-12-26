"""Content of a specified requirement item, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.artifacts.domain.content.items.analyzed_requirement import (
    RequirementType,
)
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey


class VerificationMethod(StrEnum):
    """How it is checked that a requirement holds."""

    TEST = "test"
    INSPECTION = "inspection"
    DEMONSTRATION = "demonstration"
    ANALYSIS = "analysis"


class SpecRequirementContent(BaseModel):
    """A requirement as written in the requirement specification.

    `quality_category` is set for a non-functional requirement (from the
    quality_category value list) and null otherwise; `fit_criterion` is the
    measurable threshold of a non-functional requirement. What it was built
    from (`derived_from`) and what must be met first (`depends_on`) are trace
    links.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    statement: str
    type: RequirementType
    quality_category: str | None
    priority: ListedKey
    rationale: str
    acceptance_criteria: list[str]
    fit_criterion: str | None
    verification_method: VerificationMethod
