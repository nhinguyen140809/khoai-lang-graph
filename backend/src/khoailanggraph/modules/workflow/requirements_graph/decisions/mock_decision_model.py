"""The mock provider of decisions: always confident, it answers the default of each question."""

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
)

from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionAnswer,
    DecisionModel,
    DecisionResult,
    now_ms,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )


class MockDecisionModel(DecisionModel):  # noqa: D101 - older than the rule
    provider_name = "mock"
    calibrated = True

    def decide(  # noqa: D102 - older than the rule
        self,
        decision_id: str,
        context: Mapping[str, object],  # noqa: ARG002 - older than the rule
        specs: list[DecisionSpec],
    ) -> DecisionResult:
        start = now_ms()
        answers: dict[str, DecisionAnswer] = {}
        for spec in specs:
            if spec.kind == "noul":  # noqa: PLR2004 - older than the rule
                truthy = bool(spec.default)
                answers[spec.name] = DecisionAnswer(
                    name=spec.name,
                    value=truthy,
                    probability=0.9 if truthy else 0.1,
                    confidence=0.9,
                )
            else:
                answers[spec.name] = DecisionAnswer(
                    name=spec.name,
                    value=spec.default,
                    probability=None,
                    confidence=0.9,
                )
        return DecisionResult(
            decision_id=decision_id,
            provider=self.provider_name,
            calibrated=True,
            answers=answers,
            latency_ms=now_ms() - start,
        )
