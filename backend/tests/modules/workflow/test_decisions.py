"""Bounded AI decisions: spec, mock, policy, and the provider that the settings name."""

from __future__ import annotations

from khoailanggraph.modules.execution.adapters import HookedModelClients
from khoailanggraph.modules.model_access.adapters import LlmSettings, load_registry, model_clients
from khoailanggraph.modules.workflow import DecisionProvider, DecisionSettings
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionAnswer,
    DecisionResult,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_policy import (
    ConfidencePolicy,
    DecisionAction,
    apply_confidence_policy,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
    DecisionSpec,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.gate_decisions import (
    get_decision_model,
    run_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.mock_decision_model import (
    MockDecisionModel,
)


def test_spec_model_round_trips() -> None:
    spec = DecisionSpec(name="stop", kind="noul", default=True, criteria="enough")
    assert spec.name == "stop"
    assert spec.kind == "noul"
    assert spec.default is True


def test_mock_provider_high_confidence() -> None:
    model = MockDecisionModel()
    result = model.decide("test-1", {}, [DecisionSpec(name="stop", kind="noul", default=True)])
    assert result.provider == "mock"
    assert result.calibrated is True
    assert result.answers["stop"].confidence is not None
    assert result.answers["stop"].confidence >= 0.7
    assert result.answers["stop"].value is True


def test_confidence_policy_auto() -> None:
    policy = ConfidencePolicy(auto=0.7, review=0.4)
    result = DecisionResult(
        decision_id="d",
        provider="mock",
        calibrated=True,
        answers={"stop": DecisionAnswer(name="stop", value=True, confidence=0.85)},
        latency_ms=0.1,
    )
    spec = DecisionSpec(name="stop", kind="noul", default=False)
    applied = apply_confidence_policy(result, spec, False, policy)  # noqa: FBT003 - older than the rule
    assert applied.action is DecisionAction.AUTO
    assert applied.chosen is True
    assert applied.needs_human is False


def test_confidence_policy_needs_review() -> None:
    policy = ConfidencePolicy(auto=0.7, review=0.4)
    result = DecisionResult(
        decision_id="d",
        provider="mock",
        calibrated=True,
        answers={"stop": DecisionAnswer(name="stop", value=True, confidence=0.2)},
        latency_ms=0.1,
    )
    spec = DecisionSpec(name="stop", kind="noul", default=False)
    applied = apply_confidence_policy(result, spec, "current", policy)
    assert applied.action is DecisionAction.NEEDS_REVIEW
    assert applied.needs_human is True


def test_confidence_policy_kept_low() -> None:
    policy = ConfidencePolicy(auto=0.7, review=0.4)
    result = DecisionResult(
        decision_id="d",
        provider="mock",
        calibrated=True,
        answers={"stop": DecisionAnswer(name="stop", value=True, confidence=0.5)},
        latency_ms=0.1,
    )
    spec = DecisionSpec(name="stop", kind="noul", default=False)
    applied = apply_confidence_policy(result, spec, "llm_value", policy)
    assert applied.action is DecisionAction.KEPT_LOW_CONFIDENCE
    assert applied.chosen == "llm_value"
    assert applied.needs_human is False


def _clients() -> HookedModelClients:
    """The clients of the models that the default settings name, not counted."""
    settings = LlmSettings()
    return HookedModelClients(model_clients(load_registry(settings), settings), {}, None)


def test_a_provider_that_is_off_makes_no_decision() -> None:
    off = DecisionSettings(decision_provider=DecisionProvider.OFF)
    assert get_decision_model(off, _clients()) is None
    assert run_decision(off, _clients(), "t", {}, []) is None


def test_the_mock_provider_answers() -> None:
    result = run_decision(
        DecisionSettings(decision_provider=DecisionProvider.MOCK),
        _clients(),
        "t",
        {},
        [
            DecisionSpec(
                name="x",
                kind="choice",
                default="approve",
                options=[{"value": "approve"}, {"value": "reject"}],
            ),
        ],
    )
    assert result is not None
    assert result.provider == "mock"
    assert result.answers["x"].value == "approve"
