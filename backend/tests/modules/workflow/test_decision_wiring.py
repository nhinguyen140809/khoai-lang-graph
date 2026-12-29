"""The decision-layer wiring: the three gate points of the workflow call it,
and its graded answers replace the LLM's only when the confidence policy
allows (decisions.py: Jev or mock, as the decision settings of the run name it, off by default)."""

from __future__ import annotations

from contextlib import ExitStack
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from khoailanggraph.modules.workflow import (
    DecisionProvider,
    DecisionProviders,
    DecisionSettings,
    REState,
    latest_definition,
    make_initial_state,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionAnswer,
    DecisionResult,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation import interview_turn_policy
from khoailanggraph.modules.workflow.requirements_graph.nodes import (
    type_priority_review,
    validation_pass,
)
from support.compiled_graphs import compiled_requirements_graph
from support.fake_data import DEMO_INTENT
from support.in_memory_sinks import InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow import RunModelClients
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )


ROLES = sorted(latest_definition().roles.agent_roles())


def _state() -> REState:
    return make_initial_state(
        RUN_PROJECT_ID,
        DEMO_INTENT,
        {
            "models": dict.fromkeys(ROLES, "fake:demo"),
            "review_checkpoints": [],
            "output_language": "en",
            "max_steps": 200,
            "max_cost_usd": None,
            "parameters": {
                "target_sources_num": 3,
                "target_personas_num": 3,
                "max_personas": 3,
                "max_turns": 6,
                "max_iterations": 2,
            },
        },
        first_run=True,
    )


def _result(
    decision_id: str,
    specs: list[DecisionSpec],
    confidence: float,
    override: dict[str, Any] | None = None,
) -> DecisionResult:
    """A calibrated provider that echoes every default unless overridden."""
    answers = {}
    for spec in specs:
        value = (override or {}).get(spec.name, spec.default)
        answers[spec.name] = DecisionAnswer(name=spec.name, value=value, confidence=confidence)
    return DecisionResult(
        decision_id=decision_id,
        provider="wiring-test",
        calibrated=True,
        answers=answers,
        latency_ms=1.0,
    )


def _decisions_made_by(run: object) -> ExitStack:
    """Every node that asks for a decision asks `run` instead."""
    stack = ExitStack()
    for node_module in (interview_turn_policy, type_priority_review, validation_pass):
        stack.enter_context(patch.object(node_module, "run_decision", run))
    return stack


def test_gate_points_call_the_decision_layer() -> None:
    """interview_turn_policy, spec_type_priority_review, validation_status_review
    all reach the layer; an echoing high-confidence answer changes nothing."""
    calls: list[str] = []

    def _run(
        _settings: DecisionSettings,
        _clients: RunModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
        *,
        providers: DecisionProviders | None = None,
    ) -> DecisionResult:
        calls.append(decision_id)
        return _result(decision_id, specs, 0.95)

    sink = InMemoryStepResults()
    with _decisions_made_by(_run):
        final = compiled_requirements_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    assert set(calls) >= {
        "interview_turn_policy",
        "spec_type_priority_review",
        "validation_status_review",
    }
    # The echo leaves the scripted flow exactly as it is.
    messages = [e for e in sink.items if e["kind"] == "interview_message"]
    assert len(messages) == 18


def test_high_confidence_priority_overrides_the_engineer() -> None:
    """Auto-graded answers replace the engineer's type/priority values."""

    def _run(
        _settings: DecisionSettings,
        _clients: RunModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
        *,
        providers: DecisionProviders | None = None,
    ) -> DecisionResult:
        override = {s.name: "could" for s in specs if s.name.endswith("_priority")}
        return _result(decision_id, specs, 0.95, override)

    sink = InMemoryStepResults()
    with _decisions_made_by(_run):
        final = compiled_requirements_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert specs_written
    assert all(str(e["content"].get("priority")) == "could" for e in specs_written)


def test_low_confidence_keeps_the_llm_values() -> None:
    """Between the two thresholds the engineer's own values stay."""

    def _run(
        _settings: DecisionSettings,
        _clients: RunModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
        *,
        providers: DecisionProviders | None = None,
    ) -> DecisionResult:
        override = {s.name: "could" for s in specs if s.name.endswith("_priority")}
        return _result(decision_id, specs, 0.5, override)

    sink = InMemoryStepResults()
    with _decisions_made_by(_run):
        final = compiled_requirements_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert specs_written
    assert all(str(e["content"].get("priority")) != "could" for e in specs_written)


def test_the_mock_provider_flows_through_the_real_path() -> None:
    """The mock provider (unpatched) drives the whole workflow through run_decision; mock echoes
    the LLM defaults, so the scripted flow stays identical."""
    sink = InMemoryStepResults()
    mock = DecisionSettings(decision_provider=DecisionProvider.MOCK)
    final = compiled_requirements_graph().invoke(
        _state(), context=fake_run_context(sink, decisions=mock)
    )

    assert final["status"] == "succeeded", final.get("error")
    messages = [e for e in sink.items if e["kind"] == "interview_message"]
    assert len(messages) == 18
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert all(str(e["content"].get("priority")) != "could" for e in specs_written)
