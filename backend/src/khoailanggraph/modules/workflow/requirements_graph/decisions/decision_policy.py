"""What a run does with the answer of the decision layer: applied when the model is sure enough,
the current value kept when it is not, and a human review asked for below the lower threshold."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
    DecisionValue,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
        DecisionResult,
    )
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
        DecisionSettings,
    )
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )


class ConfidencePolicy(BaseModel):  # noqa: D101 - older than the rule
    auto: float
    review: float


class DecisionAction(StrEnum):
    """What the confidence policy did with the answer to one spec."""

    AUTO = "auto"
    KEPT_LOW_CONFIDENCE = "kept_low_confidence"
    NEEDS_REVIEW = "needs_review"
    APPLIED_UNRATED = "applied_unrated"


class AppliedDecision(BaseModel):
    """What happened to one spec after the confidence policy ran."""

    name: str
    chosen: DecisionValue | None
    action: DecisionAction
    needs_human: bool = False

    @property
    def is_applied(self) -> bool:
        """Whether the answer of the decision replaces the current value: taken with enough
        confidence, or taken as it is when the provider gives no confidence."""
        return self.action in {DecisionAction.AUTO, DecisionAction.APPLIED_UNRATED}


def confidence_policy(settings: DecisionSettings) -> ConfidencePolicy:
    """How sure an answer must be to be applied, or to skip the review."""
    return ConfidencePolicy(
        auto=settings.decision_apply_confidence, review=settings.decision_skip_review_confidence
    )


def apply_confidence_policy(
    result: DecisionResult,
    spec: DecisionSpec,
    current_value: DecisionValue | None,
    policy: ConfidencePolicy,
) -> AppliedDecision:
    """The graded application of one answer: auto, keep, or human review."""
    answer = result.answers.get(spec.name)
    if answer is None or answer.value is None:
        return AppliedDecision(
            name=spec.name, chosen=current_value, action=DecisionAction.KEPT_LOW_CONFIDENCE
        )
    if not result.calibrated or answer.confidence is None:
        return AppliedDecision(
            name=spec.name, chosen=answer.value, action=DecisionAction.APPLIED_UNRATED
        )
    if answer.confidence >= policy.auto:
        return AppliedDecision(name=spec.name, chosen=answer.value, action=DecisionAction.AUTO)
    if answer.confidence >= policy.review:
        return AppliedDecision(
            name=spec.name, chosen=current_value, action=DecisionAction.KEPT_LOW_CONFIDENCE
        )
    return AppliedDecision(
        name=spec.name,
        chosen=current_value,
        action=DecisionAction.NEEDS_REVIEW,
        needs_human=True,
    )
